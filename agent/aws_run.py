# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import asyncio
import math
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from agent.benchmark_definition import BenchmarkTest
from agent.result_folders import LoadedRun, RunDescription, combine_run_results, load_run_folder

REGIONS = ("us-east-1", "us-gov-east-1", "us-gov-west-1")
NIXOS_IMAGE_OWNER = "427812963091"
CPU_QUOTA_CODE = "L-1216C47A"
SPOT_CPU_QUOTA_CODE = "L-34B43A08"
BOOT_RESERVE_MINUTES = 15
BUILD_RESERVE_MINUTES = 20
COPY_BEFORE_SHUTDOWN_MINUTES = 5
SECONDS_BETWEEN_CHECKS = 30
ALLOWED_FAILED_CHECKS = 20
SECONDS_BETWEEN_MACHINE_RENTS = 300
RETRYABLE_START_ERROR_CODES = frozenset(
    {"InsufficientInstanceCapacity", "SpotMaxPriceTooLow", "MaxSpotInstanceCountExceeded", "VcpuLimitExceeded"}
)
AWS_ENDED_SPOT_STATUS_CODES = frozenset(
    {"marked-for-termination", "instance-terminated-by-price", "instance-terminated-no-capacity"}
)
WORK_DIRECTORY = "/mnt/benchmark"


@dataclass(frozen=True)
class MachineType:
    nix_system: str
    image_architecture: str
    hourly_price_by_region: dict[str, float]
    virtual_cpus: int
    physical_cores: int


MACHINE_TYPES = {
    "c6gd.metal": MachineType(
        "aarch64-linux", "arm64", {"us-east-1": 2.4576, "us-gov-east-1": 2.9696, "us-gov-west-1": 2.9696}, 64, 64
    ),
    "m6id.metal": MachineType("x86_64-linux", "x86_64", {"us-east-1": 7.5936, "us-gov-west-1": 9.6128}, 128, 64),
}


@dataclass(frozen=True)
class AwsRunChoices:
    machine_type: str
    max_runtime_hours: float
    source_path: str
    region: str = REGIONS[0]
    image_id: str | None = None
    use_spot: bool = False


class MachineUnavailable(Exception):
    pass


@dataclass(frozen=True)
class SshMachine:
    instance_id: str
    address: str
    key_directory: Path

    @property
    def options(self) -> list[str]:
        settings = {
            "IdentityFile": self.key_directory / "login",
            "IdentitiesOnly": "yes",
            "UserKnownHostsFile": self.key_directory / "known_hosts",
            "HostKeyAlias": "nix-perf",
            "StrictHostKeyChecking": "yes",
            "BatchMode": "yes",
            "ConnectTimeout": 15,
            "ServerAliveInterval": 15,
        }
        return [part for name, value in settings.items() for part in ("-o", f"{name}={value}")]

    async def run(self, command: str) -> str:
        return await run_program("ssh", "-F", "none", *self.options, f"root@{self.address}", command)

    async def copy_folder_from(self, source: str, target: Path) -> None:
        await run_program("scp", "-F", "none", "-r", *self.options, f"root@{self.address}:{source}", str(target))


async def run_program(*command: str, **environment: str) -> str:
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, **environment},
    )
    try:
        output, errors = await process.communicate()
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise RuntimeError(f"{command[0]} failed with exit code {process.returncode}: {errors.decode()[-2000:].strip()}")
    return output.decode()


def get_hourly_price(machine_type: str, region: str) -> float:
    price = MACHINE_TYPES[machine_type].hourly_price_by_region.get(region)
    if price is None:
        raise ValueError(f"AWS does not offer {machine_type} in {region}. Choose another --aws-machine or --aws-region.")
    return price


def shutdown_after_minutes(max_runtime_hours: float, expected_minutes: int, used_minutes: int = 0) -> int:
    reserve = BOOT_RESERVE_MINUTES + BUILD_RESERVE_MINUTES + COPY_BEFORE_SHUTDOWN_MINUTES
    needed = (reserve + expected_minutes) / 60
    remaining = max_runtime_hours - used_minutes / 60
    if remaining < needed:
        if used_minutes:
            raise ValueError(
                f"Only {max(remaining, 0):.1f} hours of --max-runtime are left, but a machine needs at least {needed:.1f}."
            )
        raise ValueError(f"Each machine needs at least {needed:.1f} hours, but --max-runtime is {max_runtime_hours:g}.")
    return int(max_runtime_hours * 60) - used_minutes - BOOT_RESERVE_MINUTES


def check_cpu_core_quota(quotas: Any, needed: int, choices: AwsRunChoices) -> None:
    quota_code = SPOT_CPU_QUOTA_CODE if choices.use_spot else CPU_QUOTA_CODE
    reply = quotas.get_service_quota(ServiceCode="ec2", QuotaCode=quota_code)
    allowed = reply["Quota"]["Value"]
    if allowed < needed:
        raise ValueError(
            f"The run needs {needed} vCPUs, but the AWS account may only use {allowed:.0f}. "
            f"Request a higher limit for the quota {quota_code} in {choices.region}."
        )


def select_start_image(ec2: Any, choices: AwsRunChoices) -> dict[str, Any]:
    architecture = MACHINE_TYPES[choices.machine_type].image_architecture
    if choices.image_id:
        found: list[dict[str, Any]] = ec2.describe_images(ImageIds=[choices.image_id])["Images"]
        image = next((image for image in found if image["State"] == "available"), None)
        if image is None:
            raise ValueError(f"Image {choices.image_id} is not available in {choices.region}.")
        if image["Architecture"] != architecture:
            raise ValueError(
                f"Image {choices.image_id} is for {image['Architecture']}, "
                f"but {choices.machine_type} can only use {architecture}."
            )
        return image
    filters = [
        {"Name": "name", "Values": ["nixos/*"]},
        {"Name": "architecture", "Values": [architecture]},
        {"Name": "state", "Values": ["available"]},
    ]
    images: list[dict[str, Any]] = ec2.describe_images(Owners=[NIXOS_IMAGE_OWNER], Filters=filters)["Images"]
    if not images:
        raise ValueError(
            f"AWS has no official NixOS image for {architecture} in {choices.region}. Copy one into your account with: "
            f"nix run .#upload-aws-image -- --aws-region {choices.region} --aws-machine {choices.machine_type}"
        )
    return max(images, key=lambda image: str(image["CreationDate"]))


def create_ssh_keys(directory: Path) -> None:
    for name in ("login", "host"):
        command = ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "nix-perf", "-f", str(directory / name)]
        subprocess.run(command, check=True)
    (directory / "known_hosts").write_text(f"nix-perf {(directory / 'host.pub').read_text()}")


def auto_stop_start_script(key_directory: Path, minutes: int) -> str:
    private_key = "|".join((key_directory / "host").read_text().splitlines())
    public_key = (key_directory / "host.pub").read_text().strip()
    return (
        f"#!/bin/sh\nset -e\nshutdown -h +{minutes}\n: <<'KEYS'\n"
        f"SSH_HOST_ED25519_KEY:{private_key}\nSSH_HOST_ED25519_KEY_PUB:{public_key}\nKEYS\n"
    )


def read_own_ip_address() -> str:
    with urlopen("https://checkip.amazonaws.com", timeout=30) as reply:
        return str(reply.read().decode().strip())


def remove_machines(ec2: Any, run_name: str, machines_to_terminate: Sequence[str]) -> None:
    pages = ec2.get_paginator("describe_instances").paginate(Filters=[{"Name": "tag:Name", "Values": [run_name]}])
    instances = [item for page in pages for group in page["Reservations"] for item in group["Instances"]]
    remaining = {item["InstanceId"] for item in instances if item["State"]["Name"] != "terminated"}
    machines = []
    for instance_id in sorted(remaining | set(machines_to_terminate)):
        try:
            ec2.terminate_instances(InstanceIds=[instance_id])
            machines.append(instance_id)
        except ClientError as error:
            if error.response["Error"]["Code"] != "InvalidInstanceID.NotFound":
                raise
    if machines:
        print(f"Terminating {', '.join(machines)}", flush=True)
        ec2.get_waiter("instance_terminated").wait(InstanceIds=machines, WaiterConfig={"Delay": 15, "MaxAttempts": 120})


def spot_price_by_zone_with_default_subnet(ec2: Any, choices: AwsRunChoices) -> dict[str, float]:
    subnets = ec2.describe_subnets(Filters=[{"Name": "default-for-az", "Values": ["true"]}])["Subnets"]
    zones = {subnet["AvailabilityZone"] for subnet in subnets}
    pages = ec2.get_paginator("describe_spot_price_history").paginate(
        InstanceTypes=[choices.machine_type], ProductDescriptions=["Linux/UNIX"], StartTime=datetime.now(UTC)
    )
    entries = sorted((entry for page in pages for entry in page["SpotPriceHistory"]), key=lambda entry: entry["Timestamp"])
    prices = {entry["AvailabilityZone"]: float(entry["SpotPrice"]) for entry in entries if entry["AvailabilityZone"] in zones}
    if not prices:
        raise ValueError(f"AWS offers no {choices.machine_type} spot machines in the default subnets of {choices.region}.")
    return prices


@dataclass(frozen=True)
class RunMachines:
    ec2: Any
    run_name: str
    choices: AwsRunChoices
    image: dict[str, Any]
    security_group: str
    key_directory: Path
    zones: Sequence[str | None]
    machines_to_terminate: list[str]

    def start_machine(self, minutes: int) -> str:
        tags = [{"Key": "Name", "Value": self.run_name}, {"Key": "Project", "Value": "nix-perf"}]
        request: dict[str, Any] = {
            "ImageId": self.image["ImageId"],
            "InstanceType": self.choices.machine_type,
            "MinCount": 1,
            "MaxCount": 1,
            "KeyName": self.run_name,
            "SecurityGroupIds": [self.security_group],
            "UserData": auto_stop_start_script(self.key_directory, minutes),
            "InstanceInitiatedShutdownBehavior": "terminate",
            "MetadataOptions": {"HttpTokens": "required"},
            "BlockDeviceMappings": [
                {
                    "DeviceName": self.image["RootDeviceName"],
                    "Ebs": {"VolumeSize": 100, "VolumeType": "gp3", "DeleteOnTermination": True},
                }
            ],
            "TagSpecifications": [{"ResourceType": kind, "Tags": tags} for kind in ("instance", "volume")],
        }
        if self.choices.use_spot:
            spot_options = {
                "SpotInstanceType": "one-time",
                "InstanceInterruptionBehavior": "terminate",
                "MaxPrice": str(get_hourly_price(self.choices.machine_type, self.choices.region)),
            }
            request["InstanceMarketOptions"] = {"MarketType": "spot", "SpotOptions": spot_options}
        for zone in self.zones:
            placement = {"Placement": {"AvailabilityZone": zone}} if zone else {}
            try:
                reply = self.ec2.run_instances(**request, **placement)
            except ClientError as error:
                if error.response["Error"]["Code"] not in RETRYABLE_START_ERROR_CODES:
                    raise
                continue
            instance_id = str(reply["Instances"][0]["InstanceId"])
            self.machines_to_terminate.append(instance_id)
            print(f"Started {instance_id}. It terminates after {minutes} minutes at the latest.", flush=True)
            return instance_id
        raise MachineUnavailable(f"AWS has no free {self.choices.machine_type} machine right now.")

    def wait_for_running_machine(self, instance_id: str) -> SshMachine:
        waiter = self.ec2.get_waiter("instance_running")
        waiter.wait(InstanceIds=[instance_id], WaiterConfig={"Delay": 15, "MaxAttempts": 80})
        instance = self.ec2.describe_instances(InstanceIds=[instance_id])["Reservations"][0]["Instances"][0]
        if "PublicIpAddress" not in instance:
            raise RuntimeError(f"{instance_id} has no public IP address.")
        return SshMachine(instance_id, instance["PublicIpAddress"], self.key_directory)

    def spot_instance_is_terminated(self, instance_id: str) -> bool:
        if not self.choices.use_spot:
            return False
        filters = [{"Name": "instance-id", "Values": [instance_id]}]
        try:
            requests = self.ec2.describe_spot_instance_requests(Filters=filters)["SpotInstanceRequests"]
        except (BotoCoreError, ClientError) as error:
            print(f"warning: Could not check if AWS took {instance_id} away: {error}", file=sys.stderr, flush=True)
            return False
        return any(request["Status"]["Code"] in AWS_ENDED_SPOT_STATUS_CODES for request in requests)


@contextmanager
def machines_for_run(ec2: Any, run_name: str, choices: AwsRunChoices, key_directory: Path) -> Generator[RunMachines]:
    image = select_start_image(ec2, choices)
    zones: list[str | None] = [None]
    if choices.use_spot:
        prices = spot_price_by_zone_with_default_subnet(ec2, choices)
        zones = [*sorted(prices, key=lambda zone: prices[zone])]
        print(f"The current spot price is ${min(prices.values()):.2f} per hour in the cheapest zone.", flush=True)
    machines_to_terminate: list[str] = []
    group = None
    try:
        ec2.import_key_pair(KeyName=run_name, PublicKeyMaterial=(key_directory / "login.pub").read_bytes())
        group = ec2.create_security_group(GroupName=run_name, Description="SSH access for a nix-perf run")["GroupId"]
        ec2.authorize_security_group_ingress(
            GroupId=group, IpProtocol="tcp", FromPort=22, ToPort=22, CidrIp=f"{read_own_ip_address()}/32"
        )
        yield RunMachines(ec2, run_name, choices, image, group, key_directory, zones, machines_to_terminate)
    finally:
        try:
            cleanup_steps: list[Callable[[], object]] = [
                partial(remove_machines, ec2, run_name, machines_to_terminate),
                partial(ec2.delete_key_pair, KeyName=run_name),
            ]
            if group is not None:
                cleanup_steps.append(partial(ec2.delete_security_group, GroupId=group))
            for remove in cleanup_steps:
                try:
                    remove()
                except (BotoCoreError, ClientError) as error:
                    print(
                        f"warning: The cleanup after the run failed: {error}\n"
                        f"Every machine stops at its own shutdown timer. Check in the AWS console that nothing with the "
                        f"name {run_name} is left.",
                        file=sys.stderr,
                        flush=True,
                    )
        except BaseException:
            print(f"error: Check in the AWS console that nothing with the name {run_name} is left.", file=sys.stderr)
            raise


async def wait_for_ssh(machine: SshMachine) -> None:
    try:
        async with asyncio.timeout(BOOT_RESERVE_MINUTES * 60):
            while True:
                try:
                    await machine.run("systemctl is-active amazon-init.service")
                    break
                except RuntimeError:
                    await asyncio.sleep(SECONDS_BETWEEN_CHECKS)
    except TimeoutError:
        raise RuntimeError(
            f"{machine.address} did not accept SSH connections within {BOOT_RESERVE_MINUTES} minutes."
        ) from None
    try:
        await machine.run("test -e /run/systemd/shutdown/scheduled")
    except RuntimeError as error:
        raise RuntimeError(
            f"The machine at {machine.address} has no automatic shutdown, so it could run longer than --max-runtime."
        ) from error


async def format_and_mount_local_disk(machine: SshMachine) -> None:
    await machine.run(
        "set -eu; disk=$(ls /dev/disk/by-id/nvme-Amazon_EC2_NVMe_Instance_Storage_* | head -n 1); "
        f'mkfs.ext4 -q "$disk"; mkdir -p {WORK_DIRECTORY}; mount "$disk" {WORK_DIRECTORY}; mkdir {WORK_DIRECTORY}/tmp'
    )


async def wait_for_benchmark_end(machine: SshMachine) -> None:
    failed_checks = 0
    while True:
        try:
            state = (await machine.run("systemctl show nix-perf --property=SubState --value")).strip()
            failed_checks = 0
        except RuntimeError:
            failed_checks += 1
            if failed_checks > ALLOWED_FAILED_CHECKS:
                raise
        else:
            if state in ("exited", "failed", "dead"):
                return
        await asyncio.sleep(SECONDS_BETWEEN_CHECKS)


async def shut_down_soon(machine: SshMachine, machine_set: int) -> None:
    """Stop the machine from inside once its results are copied. The instance terminates itself on shutdown, so no AWS
    credentials are needed; they can have expired during a long run."""
    try:
        await machine.run("shutdown -h +1")
    except RuntimeError as error:
        print(f"warning: Machine set {machine_set + 1} could not schedule its own shutdown: {error}", file=sys.stderr, flush=True)


def terminate_quietly(machines: RunMachines, instance_id: str) -> None:
    """Terminate the machine, but never lose the results over it: the machine also stops at its own shutdown timer."""
    try:
        machines.ec2.terminate_instances(InstanceIds=[instance_id])
        machines.machines_to_terminate.remove(instance_id)
    except (BotoCoreError, ClientError) as error:
        print(
            f"warning: Could not terminate {instance_id}: {error}\nIt stops at its own shutdown timer.",
            file=sys.stderr,
            flush=True,
        )


async def run_machine_set_on_aws(
    machine: SshMachine,
    machine_set: int,
    description: RunDescription,
    choices: AwsRunChoices,
    minutes: int,
    target: Path,
) -> LoadedRun:
    await wait_for_ssh(machine)
    await format_and_mount_local_disk(machine)
    print(f"Machine set {machine_set + 1}: copying the benchmark to {machine.address}", flush=True)
    nix = ("nix", "--extra-experimental-features", "nix-command flakes")
    await run_program(
        *nix, "flake", "archive", "--to", f"ssh-ng://root@{machine.address}", f"path:{choices.source_path}",
        NIX_SSHOPTS=shlex.join(machine.options),
    )
    results = f"{WORK_DIRECTORY}/{description.name}"
    app = f"path:{choices.source_path}#{description.app}"
    benchmark_command = [
        *nix, "run", app, "--", "--size", description.size, "--random-value", description.random_value,
        "--machine-set", str(machine_set), "--output", results, *description.repeat_options,
    ]
    uptime = float((await machine.run("cut -d ' ' -f 1 /proc/uptime")).strip())
    seconds = int((minutes - COPY_BEFORE_SHUTDOWN_MINUTES) * 60 - uptime)
    service = ["systemd-run", "--unit=nix-perf", "--remain-after-exit", "--setenv=HOME=/root"]
    service += [f"--property=RuntimeMaxSec={seconds}", "--property=KillMode=mixed"]
    # The Nix client keeps file descriptors for every derivation it builds at once; on a
    # metal host with max-jobs=auto that exceeds the default limit of 1024 of a unit.
    service += ["--property=LimitNOFILE=1048576"]
    service += [f"--setenv=TMPDIR={WORK_DIRECTORY}/tmp", "--setenv=PATH=/run/current-system/sw/bin"]
    await machine.run(shlex.join([*service, *benchmark_command]))
    print(f"Machine set {machine_set + 1}: measuring", flush=True)
    await wait_for_benchmark_end(machine)
    try:
        await machine.copy_folder_from(results, target)
    except (RuntimeError, OSError) as error:
        log = await machine.run("journalctl --unit=nix-perf --lines=40 --output=cat")
        raise RuntimeError(f"Machine set {machine_set + 1} has no results. Its last messages were:\n{log}") from error
    await shut_down_soon(machine, machine_set)
    run = load_run_folder(target)
    if not run.environment.get(str(machine_set), {}).get("separate_cpu_cores"):
        raise RuntimeError(f"Machine set {machine_set + 1} has no complete results with separate CPU cores.")
    measured = run.description
    return replace(run, description=replace(description, started=measured.started, finished=measured.finished))


async def rent_and_measure_machine_set(
    machines: RunMachines, machine_set: int, description: RunDescription, minutes: int, target: Path
) -> LoadedRun:
    instance_id = await asyncio.to_thread(machines.start_machine, minutes)
    try:
        machine = await asyncio.to_thread(machines.wait_for_running_machine, instance_id)
        run = await run_machine_set_on_aws(machine, machine_set, description, machines.choices, minutes, target)
        if run.description.finished is None and machines.spot_instance_is_terminated(instance_id):
            raise MachineUnavailable("AWS took the machine away.")
        return run
    except (RuntimeError, OSError, ValueError, BotoCoreError, ClientError) as error:
        if machines.spot_instance_is_terminated(instance_id):
            raise MachineUnavailable("AWS took the machine away.") from error
        raise
    finally:
        terminate_quietly(machines, instance_id)


async def repeat_machine_set_measurement(
    machines: RunMachines, machine_set: int, description: RunDescription, expected_minutes: int, target: Path
) -> LoadedRun | None:
    started = time.time()
    while True:
        try:
            used_minutes = math.floor((time.time() - started) / 60)
            minutes = shutdown_after_minutes(machines.choices.max_runtime_hours, expected_minutes, used_minutes)
            return await rent_and_measure_machine_set(machines, machine_set, description, minutes, target)
        except MachineUnavailable as reason:
            print(
                f"Machine set {machine_set + 1}: {reason} It starts again on a new machine in "
                f"{SECONDS_BETWEEN_MACHINE_RENTS // 60} minutes.",
                flush=True,
            )
            shutil.rmtree(target, ignore_errors=True)
            await asyncio.sleep(SECONDS_BETWEEN_MACHINE_RENTS)
        except Exception as error:
            print(f"error: Machine set {machine_set + 1} is incomplete: {error}", file=sys.stderr, flush=True)
            return None


async def run_machine_sets(
    machines: RunMachines, count: int, description: RunDescription, expected_minutes: int, directory: Path
) -> LoadedRun:
    results = await asyncio.gather(
        *(
            repeat_machine_set_measurement(machines, number, description, expected_minutes, directory / str(number))
            for number in range(count)
        )
    )
    runs = [run for run in results if run is not None]
    if not runs:
        raise RuntimeError("No machine set has results.")
    run = combine_run_results(runs)
    return run if len(runs) == count else replace(run, description=replace(run.description, finished=None))


def run_benchmarks_on_rented_machines(
    benchmark: BenchmarkTest, description: RunDescription, choices: AwsRunChoices, folder: Path
) -> LoadedRun:
    machine_type = MACHINE_TYPES[choices.machine_type]
    hourly_price = get_hourly_price(choices.machine_type, choices.region)
    size = benchmark.size_of_run(description.size, description.test_mode)
    count = size.machine_sets
    measurements = len(benchmark.tool_labels) * size.inputs_per_machine_set * size.repetitions
    if sum(machine.cpu_cores * len(machine.vm_names) for machine in benchmark.machines.values()) >= machine_type.physical_cores:
        raise ValueError(f"The virtual machines of {benchmark.test} need more CPU cores than {choices.machine_type} has.")
    expected_minutes = measurements * benchmark.expected_minutes_of_run(description.test_mode)
    shutdown_after_minutes(choices.max_runtime_hours, expected_minutes)
    print(
        f"About to rent {count} {'spot ' if choices.use_spot else ''}machines of type {choices.machine_type}, "
        f"each with its replacements for up to {choices.max_runtime_hours:g} "
        f"hours. Maximum cost is about ${choices.max_runtime_hours * hourly_price * count:.2f}.",
        flush=True,
    )
    session = boto3.Session(region_name=choices.region)
    check_cpu_core_quota(session.client("service-quotas"), count * machine_type.virtual_cpus, choices)

    with tempfile.TemporaryDirectory(prefix="nix-perf-aws-") as name:
        directory = Path(name)
        create_ssh_keys(directory)
        ec2 = session.client("ec2")
        with machines_for_run(ec2, description.name, choices, directory) as machines:
            run = asyncio.run(run_machine_sets(machines, count, description, expected_minutes, directory))
            run.write(folder)
            for logs in directory.glob("*/logs"):
                shutil.copytree(logs, folder / "logs", dirs_exist_ok=True)
    return run
