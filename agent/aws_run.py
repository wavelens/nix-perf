# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import asyncio
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import boto3

from agent.benchmark_definition import BenchmarkTest
from agent.result_folders import LoadedRun, RunDescription, combine_run_results, load_run_folder

REGIONS = ("us-east-1", "us-gov-east-1", "us-gov-west-1")
NIXOS_IMAGE_OWNER = "427812963091"
CPU_QUOTA_CODE = "L-1216C47A"
BOOT_RESERVE_MINUTES = 15
BUILD_RESERVE_MINUTES = 20
COPY_BEFORE_SHUTDOWN_MINUTES = 5
SECONDS_BETWEEN_CHECKS = 30
ALLOWED_FAILED_CHECKS = 20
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
    max_cost_dollars: float
    source_path: str
    region: str = REGIONS[0]
    image_id: str | None = None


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


def minimum_price_limit(hourly_price: float, machine_count: int, minutes_per_machine: int) -> float:
    reserve = BOOT_RESERVE_MINUTES + BUILD_RESERVE_MINUTES + COPY_BEFORE_SHUTDOWN_MINUTES
    return (reserve + minutes_per_machine) / 60 * hourly_price * machine_count


def max_hours_per_machine(
    hourly_price: float, machine_count: int, minutes_per_machine: int, max_cost_dollars: float
) -> float:
    needed = minimum_price_limit(hourly_price, machine_count, minutes_per_machine)
    if max_cost_dollars < needed:
        raise ValueError(f"The run needs a price limit of at least ${needed:.2f}, but --max-cost is ${max_cost_dollars:.2f}.")
    return max_cost_dollars / (hourly_price * machine_count)


def check_cpu_core_quota(quotas: Any, needed: int, region: str) -> None:
    reply = quotas.get_service_quota(ServiceCode="ec2", QuotaCode=CPU_QUOTA_CODE)
    allowed = reply["Quota"]["Value"]
    if allowed < needed:
        raise ValueError(
            f"The run needs {needed} vCPUs, but the AWS account may only use {allowed:.0f}. "
            f"Request a higher limit for the quota {CPU_QUOTA_CODE} in {region}."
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


def remove_machines(ec2: Any, run_name: str, created: Sequence[str]) -> None:
    pages = ec2.get_paginator("describe_instances").paginate(Filters=[{"Name": "tag:Name", "Values": [run_name]}])
    tagged = {item["InstanceId"] for page in pages for group in page["Reservations"] for item in group["Instances"]}
    machines = sorted(tagged | set(created))
    if machines:
        ec2.terminate_instances(InstanceIds=machines)
        print(f"Terminating {', '.join(machines)}", flush=True)
        ec2.get_waiter("instance_terminated").wait(InstanceIds=machines, WaiterConfig={"Delay": 15, "MaxAttempts": 120})


@contextmanager
def temporary_machines(
    ec2: Any, run_name: str, choices: AwsRunChoices, count: int, minutes: int, key_directory: Path
) -> Generator[list[SshMachine]]:
    image = select_start_image(ec2, choices)
    tags = [{"Key": "Name", "Value": run_name}, {"Key": "Project", "Value": "nix-perf"}]
    created: list[str] = []
    group = None
    try:
        ec2.import_key_pair(KeyName=run_name, PublicKeyMaterial=(key_directory / "login.pub").read_bytes())
        group = ec2.create_security_group(GroupName=run_name, Description="SSH access for a nix-perf run")["GroupId"]
        ec2.authorize_security_group_ingress(
            GroupId=group, IpProtocol="tcp", FromPort=22, ToPort=22, CidrIp=f"{read_own_ip_address()}/32"
        )
        reply = ec2.run_instances(
            ImageId=image["ImageId"],
            InstanceType=choices.machine_type,
            MinCount=count,
            MaxCount=count,
            KeyName=run_name,
            SecurityGroupIds=[group],
            UserData=auto_stop_start_script(key_directory, minutes),
            InstanceInitiatedShutdownBehavior="terminate",
            MetadataOptions={"HttpTokens": "required"},
            BlockDeviceMappings=[
                {
                    "DeviceName": image["RootDeviceName"],
                    "Ebs": {"VolumeSize": 100, "VolumeType": "gp3", "DeleteOnTermination": True},
                }
            ],
            TagSpecifications=[{"ResourceType": kind, "Tags": tags} for kind in ("instance", "volume")],
        )
        created += [instance["InstanceId"] for instance in reply["Instances"]]
        print(f"Started {', '.join(created)}. Each one terminates after {minutes} minutes at the latest.", flush=True)
        ec2.get_waiter("instance_running").wait(InstanceIds=created, WaiterConfig={"Delay": 15, "MaxAttempts": 80})
        running = ec2.describe_instances(InstanceIds=created)["Reservations"]
        yield [
            SshMachine(instance["InstanceId"], instance["PublicIpAddress"], key_directory)
            for reservation in running
            for instance in reservation["Instances"]
        ]
    finally:
        try:
            remove_machines(ec2, run_name, created)
            ec2.delete_key_pair(KeyName=run_name)
            if group is not None:
                ec2.delete_security_group(GroupId=group)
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
            f"The machine at {machine.address} has no automatic shutdown, so the costs could exceed the limit."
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
        "--machine-set", str(machine_set), "--output", results,
    ]
    uptime = float((await machine.run("cut -d ' ' -f 1 /proc/uptime")).strip())
    seconds = int((minutes - COPY_BEFORE_SHUTDOWN_MINUTES) * 60 - uptime)
    service = ["systemd-run", "--unit=nix-perf", "--remain-after-exit", "--setenv=HOME=/root"]
    service += [f"--property=RuntimeMaxSec={seconds}", "--property=KillMode=mixed"]
    service += [f"--setenv=TMPDIR={WORK_DIRECTORY}/tmp", "--setenv=PATH=/run/current-system/sw/bin"]
    await machine.run(shlex.join([*service, *benchmark_command]))
    print(f"Machine set {machine_set + 1}: measuring", flush=True)
    await wait_for_benchmark_end(machine)
    try:
        await machine.copy_folder_from(results, target)
        run = load_run_folder(target)
    except (RuntimeError, OSError) as error:
        log = await machine.run("journalctl --unit=nix-perf --lines=40 --output=cat")
        raise RuntimeError(f"Machine set {machine_set + 1} has no results. Its last messages were:\n{log}") from error
    if not run.environment.get(str(machine_set), {}).get("separate_cpu_cores"):
        raise RuntimeError(f"Machine set {machine_set + 1} has no complete results with separate CPU cores.")
    measured = run.description
    return replace(run, description=replace(description, started=measured.started, finished=measured.finished))


async def run_machine_sets(
    ec2: Any,
    machines: Sequence[SshMachine],
    description: RunDescription,
    choices: AwsRunChoices,
    minutes: int,
    directory: Path,
) -> LoadedRun:
    async def measure_machine_set(number: int, machine: SshMachine) -> LoadedRun | None:
        try:
            return await run_machine_set_on_aws(machine, number, description, choices, minutes, directory / str(number))
        except (RuntimeError, OSError, ValueError) as error:
            print(f"error: Machine set {number + 1} is incomplete: {error}", file=sys.stderr, flush=True)
            return None
        finally:
            ec2.terminate_instances(InstanceIds=[machine.instance_id])

    results = await asyncio.gather(*(measure_machine_set(*item) for item in enumerate(machines)))
    runs = [run for run in results if run is not None]
    if not runs:
        raise RuntimeError("No machine set has results.")
    run = combine_run_results(runs)
    return run if len(runs) == len(machines) else replace(run, description=replace(run.description, finished=None))


def run_benchmarks_on_rented_machines(
    benchmark: BenchmarkTest, description: RunDescription, choices: AwsRunChoices, folder: Path
) -> LoadedRun:
    machine_type = MACHINE_TYPES[choices.machine_type]
    hourly_price = get_hourly_price(choices.machine_type, choices.region)
    size = benchmark.size_with_name(description.size)
    count = size.machine_sets
    measurements = len(benchmark.tool_labels) * size.inputs_per_machine_set * size.repetitions
    if sum(machine.cpu_cores * len(machine.vm_names) for machine in benchmark.machines.values()) >= machine_type.physical_cores:
        raise ValueError(f"The virtual machines of {benchmark.test} need more CPU cores than {choices.machine_type} has.")
    expected_minutes = measurements * benchmark.expected_measurement_minutes
    hours = max_hours_per_machine(hourly_price, count, expected_minutes, choices.max_cost_dollars)
    minutes = int(hours * 60) - BOOT_RESERVE_MINUTES
    session = boto3.Session(region_name=choices.region)
    check_cpu_core_quota(session.client("service-quotas"), count * machine_type.virtual_cpus, choices.region)

    with tempfile.TemporaryDirectory(prefix="nix-perf-aws-") as name:
        directory = Path(name)
        create_ssh_keys(directory)
        ec2 = session.client("ec2")
        with temporary_machines(ec2, description.name, choices, count, minutes, directory) as machines:
            run = asyncio.run(run_machine_sets(ec2, machines, description, choices, minutes, directory))
            run.write(folder)
            for logs in directory.glob("*/logs"):
                shutil.copytree(logs, folder / "logs", dirs_exist_ok=True)
    return run
