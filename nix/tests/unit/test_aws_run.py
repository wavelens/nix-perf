# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import asyncio
import base64
import json
import subprocess
import time
from collections.abc import Generator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import boto3
import pytest
from botocore.client import BaseClient
from botocore.exceptions import ClientError
from moto import mock_aws
from moto.ec2.models import ec2_backends

from agent import aws_run
from agent.__main__ import NixAppEnv, add_official_random_value
from agent.aws_run import AwsRunChoices, SshMachine, run_benchmarks_on_rented_machines
from agent.benchmark_definition import MachineResources
from agent.result_folders import LoadedRun, RunSource
from conftest import SIGNATURE, MakeRun

SECONDS = {"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}
CHOICES = AwsRunChoices("c6gd.metal", 3.0, "/nix/store/source")
SPOT_CHOICES = replace(CHOICES, use_spot=True)


def register_arm_image(ec2: Any, name: str) -> str:
    image: str = ec2.register_image(Name=name)["ImageId"]
    ec2_backends["123456789012"][ec2.meta.region_name].amis[image].architecture = "arm64"
    return image


@pytest.fixture
def ec2(monkeypatch: pytest.MonkeyPatch) -> Generator[Any]:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.setattr(aws_run, "NIXOS_IMAGE_OWNER", "123456789012")
    monkeypatch.setattr(aws_run, "read_own_ip_address", lambda: "192.0.2.1")
    monkeypatch.setattr(aws_run, "check_cpu_core_quota", lambda quotas, needed, choices: None)
    monkeypatch.setattr(aws_run, "SECONDS_BETWEEN_CHECKS", 0)
    monkeypatch.setattr(aws_run, "SECONDS_BETWEEN_MACHINE_RENTS", 0)
    with mock_aws():
        client = boto3.client("ec2", region_name=CHOICES.region)
        for version in ("26.05", "26.11"):
            register_arm_image(client, f"nixos/{version}")
        yield client


def states_of_machines(ec2: Any) -> list[str]:
    return [item["State"]["Name"] for group in ec2.describe_instances()["Reservations"] for item in group["Instances"]]


def assert_nothing_is_left(ec2: Any, machine_count: int = 3) -> None:
    assert states_of_machines(ec2) == ["terminated"] * machine_count
    assert ec2.describe_key_pairs()["KeyPairs"] == []
    assert [group["GroupName"] for group in ec2.describe_security_groups()["SecurityGroups"]] == ["default"]


@pytest.mark.parametrize("broken_machine_set", [None, 1])
def test_run_combines_all_machines_and_removes_them(
    ec2: Any,
    tmp_path: Path,
    make_run: MakeRun,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    broken_machine_set: int | None,
) -> None:
    run = make_run(SECONDS, source=RunSource.AWS_TRIAL)
    commands: list[tuple[str, ...]] = []

    async def fake_program(*command: str, **environment: str) -> str:
        commands.append(command)
        if command[0] == "scp":
            number = int(Path(command[-1]).name)
            if number == broken_machine_set:
                raise RuntimeError("no results")
            own = [item for item in run.measurements if item.machine_set == number]
            environment_facts = {str(number): run.environment[str(number)]}
            remote = replace(run.description, source=RunSource.LOCAL, revision="unknown", commit_time=0)
            replace(run, description=remote, measurements=own, environment=environment_facts).write(Path(command[-1]))
            (Path(command[-1]) / "logs").mkdir()
            (Path(command[-1]) / "logs" / f"{number}.log").write_text("log")
        if "uptime" in command[-1]:
            return "120.5\n"
        return "exited" if "SubState" in command[-1] else ""

    monkeypatch.setattr(aws_run, "run_program", fake_program)
    result = run_benchmarks_on_rented_machines(run.benchmark, run.description, CHOICES, tmp_path / "run")
    assert "Maximum cost is about $22.12." in capsys.readouterr().out
    good = {number for number in range(3) if number != broken_machine_set}
    assert result.measurements == [item for item in run.measurements if item.machine_set in good]
    assert (result == run) == (broken_machine_set is None)
    assert (result.description.finished is None) == (broken_machine_set is not None)
    assert {path.name for path in (tmp_path / "run/logs").iterdir()} == {f"{number}.log" for number in good}
    started = [command[-1] for command in commands if "systemd-run" in command[-1]]
    assert len(started) == 3
    assert "path:/nix/store/source#scheduler-all-chain" in started[0]
    assert "RuntimeMaxSec=" in started[0] and "--without-tool" not in started[0]
    assert_nothing_is_left(ec2)


def test_machines_leave_out_the_same_tools(
    ec2: Any, tmp_path: Path, make_run: MakeRun, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = make_run(SECONDS, source=RunSource.AWS_TRIAL)
    commands: list[str] = []

    async def fake_program(*command: str, **environment: str) -> str:
        commands.append(command[-1])
        if command[0] == "scp":
            raise RuntimeError("no results")
        if "uptime" in command[-1]:
            return "120.5\n"
        return "exited" if "SubState" in command[-1] else ""

    monkeypatch.setattr(aws_run, "run_program", fake_program)
    description = replace(run.description, without_tools=("gradient",))
    with pytest.raises(RuntimeError, match="No machine set has results"):
        run_benchmarks_on_rented_machines(run.benchmark, description, CHOICES, tmp_path / "run")
    started = [command for command in commands if "systemd-run" in command]
    assert len(started) == 3 and all(command.endswith("--without-tool gradient") for command in started)


@pytest.mark.parametrize("error", [RuntimeError("broken"), KeyboardInterrupt()])
def test_machines_are_removed_after_an_error(
    ec2: Any, tmp_path: Path, make_run: MakeRun, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    async def broken_program(*command: str, **environment: str) -> str:
        if "mkfs" in command[-1]:
            raise error
        return ""

    monkeypatch.setattr(aws_run, "run_program", broken_program)
    run = make_run(SECONDS, source=RunSource.AWS_TRIAL)
    with pytest.raises((RuntimeError, KeyboardInterrupt)):
        run_benchmarks_on_rented_machines(run.benchmark, run.description, CHOICES, tmp_path / "run")
    assert_nothing_is_left(ec2)
    assert not (tmp_path / "run").exists()


def test_failed_machine_is_removed_while_others_measure(
    ec2: Any, tmp_path: Path, make_run: MakeRun, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = make_run(SECONDS, source=RunSource.AWS_TRIAL)
    states: list[list[str]] = []

    async def fake_machine_set(machine: SshMachine, number: int, *_: object) -> LoadedRun:
        if number == 0:
            raise RuntimeError("no automatic shutdown")
        async with asyncio.timeout(30):
            while states_of_machines(ec2).count("terminated") < 1:
                await asyncio.sleep(0.05)
        states.append(states_of_machines(ec2))
        return replace(run, measurements=[item for item in run.measurements if item.machine_set == number])

    monkeypatch.setattr(aws_run, "run_machine_set_on_aws", fake_machine_set)
    result = run_benchmarks_on_rented_machines(run.benchmark, run.description, CHOICES, tmp_path / "run")
    assert states[0].count("terminated") == 1
    assert result.description.finished is None
    assert_nothing_is_left(ec2)


def test_start_request_limits_time_and_access(ec2: Any, tmp_path: Path) -> None:
    requests: list[dict[str, Any]] = []
    ec2.meta.events.register("before-parameter-build.ec2.RunInstances", lambda params, **_: requests.append(params))
    aws_run.create_ssh_keys(tmp_path)
    with aws_run.machines_for_run(ec2, "run", CHOICES, tmp_path) as machines:
        machines.start_machine(45)
        group = next(item for item in ec2.describe_security_groups()["SecurityGroups"] if item["GroupName"] == "run")
    assert "InstanceMarketOptions" not in requests[0]
    assert requests[0]["InstanceInitiatedShutdownBehavior"] == "terminate"
    assert b"shutdown -h +45" in base64.b64decode(requests[0]["UserData"])
    images = {image["ImageId"]: image["Name"] for image in ec2.describe_images(Owners=["self"])["Images"]}
    assert images[requests[0]["ImageId"]].startswith("nixos/")
    assert [item["CidrIp"] for rule in group["IpPermissions"] for item in rule["IpRanges"]] == ["192.0.2.1/32"]


def test_start_script_is_valid_and_gives_nixos_the_host_key(tmp_path: Path) -> None:
    aws_run.create_ssh_keys(tmp_path)
    script = tmp_path / "script"
    script.write_text(aws_run.auto_stop_start_script(tmp_path, 45))
    subprocess.run(["sh", "-n", str(script)], check=True)
    command = ["sed", "s/|/\\n/g; s/SSH_HOST_ED25519_KEY://; t; d", str(script)]
    key = subprocess.run(command, check=True, capture_output=True, text=True).stdout
    assert key == (tmp_path / "host").read_text()


def test_machines_shut_down_within_the_time_limit() -> None:
    assert aws_run.shutdown_after_minutes(2.0, 80) + aws_run.BOOT_RESERVE_MINUTES == 120
    with pytest.raises(ValueError, match="at least 2.0 hours, but --max-runtime is 1.9"):
        aws_run.shutdown_after_minutes(1.9, 80)
    assert aws_run.shutdown_after_minutes(3.0, 80, 60) + aws_run.BOOT_RESERVE_MINUTES == 120
    with pytest.raises(ValueError, match="Only 1.9 hours of --max-runtime are left"):
        aws_run.shutdown_after_minutes(3.0, 80, 66)


def test_prices_depend_on_the_region() -> None:
    price = aws_run.get_hourly_price("c6gd.metal", "us-east-1")
    assert aws_run.get_hourly_price("c6gd.metal", "us-gov-west-1") > price
    with pytest.raises(ValueError, match="does not offer m6id.metal in us-gov-east-1"):
        aws_run.get_hourly_price("m6id.metal", "us-gov-east-1")


def test_govcloud_run_needs_own_image(ec2: Any, tmp_path: Path) -> None:
    govcloud = boto3.client("ec2", region_name="us-gov-west-1")
    choices = replace(CHOICES, region="us-gov-west-1")
    with pytest.raises(ValueError, match="no official NixOS image for arm64 in us-gov-west-1"):
        aws_run.select_start_image(govcloud, choices)
    image = register_arm_image(govcloud, "own-image")
    own = replace(choices, image_id=image)
    aws_run.create_ssh_keys(tmp_path)
    with aws_run.machines_for_run(govcloud, "run", own, tmp_path) as machines:
        machines.start_machine(45)
        reservations = govcloud.describe_instances()["Reservations"]
        assert reservations[0]["Instances"][0]["ImageId"] == image
        assert states_of_machines(ec2) == []
    with pytest.raises(ValueError, match="can only use x86_64"):
        aws_run.select_start_image(govcloud, replace(own, machine_type="m6id.metal"))
    with pytest.raises(ClientError):
        aws_run.select_start_image(ec2, own)
    ec2_backends["123456789012"]["us-gov-west-1"].amis[image].state = "failed"
    with pytest.raises(ValueError, match="not available in us-gov-west-1"):
        aws_run.select_start_image(govcloud, own)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"expected_measurement_minutes": 24 * 60}, "--max-runtime is 3"),
        ({"machines": {"builder": MachineResources([f"builder{n}" for n in range(32)], 2, 3072, 8192)}}, "more CPU cores"),
    ],
)
def test_too_large_benchmark_is_rejected(
    changes: dict[str, Any], message: str, make_run: MakeRun, tmp_path: Path
) -> None:
    run = make_run(SECONDS)
    with pytest.raises(ValueError, match=message):
        run_benchmarks_on_rented_machines(replace(run.benchmark, **changes), run.description, CHOICES, tmp_path / "run")


def test_machine_without_automatic_shutdown_is_rejected(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    async def program(*command: str, **environment: str) -> str:
        if "shutdown" in command[-1]:
            raise RuntimeError("exit code 1")
        return ""

    monkeypatch.setattr(aws_run, "run_program", program)
    with pytest.raises(RuntimeError, match="no automatic shutdown"):
        asyncio.run(aws_run.wait_for_ssh(SshMachine("i-1", "192.0.2.1", tmp_path)))


def test_unreachable_machine_is_reported(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    async def program(*command: str, **environment: str) -> str:
        raise RuntimeError("connection refused")

    monkeypatch.setattr(aws_run, "run_program", program)
    monkeypatch.setattr(aws_run, "SECONDS_BETWEEN_CHECKS", 0)
    monkeypatch.setattr(aws_run, "BOOT_RESERVE_MINUTES", 0.001)
    with pytest.raises(RuntimeError, match="did not accept SSH"):
        asyncio.run(aws_run.wait_for_ssh(SshMachine("i-1", "192.0.2.1", tmp_path)))


def test_low_cpu_quota_is_rejected() -> None:
    class Quotas:
        def get_service_quota(self, QuotaCode: str, **_: str) -> dict[str, dict[str, float]]:
            return {"Quota": {"Value": 32.0 if QuotaCode == "L-34B43A08" else 64.0}}

    aws_run.check_cpu_core_quota(Quotas(), 64, CHOICES)
    with pytest.raises(ValueError, match="needs 64 vCPUs.*L-34B43A08 in us-east-1"):
        aws_run.check_cpu_core_quota(Quotas(), 64, SPOT_CHOICES)


def set_spot_request_status_code(monkeypatch: pytest.MonkeyPatch, codes: dict[str, str]) -> None:
    make_api_call = BaseClient._make_api_call  # type: ignore[attr-defined]

    def call(client: Any, operation: str, parameters: dict[str, Any]) -> Any:
        if operation != "DescribeSpotInstanceRequests":
            return make_api_call(client, operation, parameters)
        code = codes.get(parameters["Filters"][0]["Values"][0], "fulfilled")
        return {"SpotInstanceRequests": [{"Status": {"Code": code}}]}

    monkeypatch.setattr(BaseClient, "_make_api_call", call)


@pytest.mark.parametrize("has_partial_results", [False, True])
def test_spot_machine_loss_replaces_and_restarts_measurement(
    ec2: Any, tmp_path: Path, make_run: MakeRun, monkeypatch: pytest.MonkeyPatch, has_partial_results: bool
) -> None:
    run = make_run(SECONDS, source=RunSource.AWS_TRIAL)
    codes: dict[str, str] = {}
    set_spot_request_status_code(monkeypatch, codes)

    async def fake_machine_set(machine: SshMachine, number: int, *rest: Any) -> LoadedRun:
        target: Path = rest[-1]
        assert not target.exists()
        (target / "logs").mkdir(parents=True)
        own = [item for item in run.measurements if item.machine_set == number]
        if number == 1 and not codes:
            codes[machine.instance_id] = "instance-terminated-no-capacity"
            (target / "logs" / "interrupted.log").write_text("log")
            if not has_partial_results:
                raise RuntimeError("connection lost")
            return replace(run, description=replace(run.description, finished=None), measurements=own[:1])
        (target / "logs" / f"{number}.log").write_text("log")
        return replace(run, measurements=own, environment={str(number): run.environment[str(number)]})

    monkeypatch.setattr(aws_run, "run_machine_set_on_aws", fake_machine_set)
    result = run_benchmarks_on_rented_machines(run.benchmark, run.description, SPOT_CHOICES, tmp_path / "run")
    assert result == run
    assert {path.name for path in (tmp_path / "run/logs").iterdir()} == {"0.log", "1.log", "2.log"}
    assert_nothing_is_left(ec2, machine_count=4)


def test_interrupted_machine_set_not_measured_when_runtime_low(
    ec2: Any,
    tmp_path: Path,
    make_run: MakeRun,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run = make_run(SECONDS, source=RunSource.AWS_TRIAL)
    codes: dict[str, str] = {}
    set_spot_request_status_code(monkeypatch, codes)
    hours_passed = 0.0
    monkeypatch.setattr(aws_run, "time", SimpleNamespace(time=lambda: hours_passed * 3600))

    async def fake_machine_set(machine: SshMachine, *_: object) -> LoadedRun:
        nonlocal hours_passed
        hours_passed = 2.9
        codes[machine.instance_id] = "marked-for-termination"
        raise RuntimeError("connection lost")

    monkeypatch.setattr(aws_run, "run_machine_set_on_aws", fake_machine_set)
    with pytest.raises(RuntimeError, match="No machine set has results"):
        run_benchmarks_on_rented_machines(run.benchmark, run.description, SPOT_CHOICES, tmp_path / "run")
    assert "Only 0.1 hours of --max-runtime are left" in capsys.readouterr().err
    assert_nothing_is_left(ec2)


def test_spot_machine_starts_in_cheapest_zone_with_next_zone_fallback(
    ec2: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prices = {"us-east-1a": 0.9, "us-east-1b": 0.7, "us-east-1c": 0.8}
    monkeypatch.setattr(aws_run, "spot_price_by_zone_with_default_subnet", lambda *_: prices)
    requests: list[dict[str, Any]] = []
    make_api_call = BaseClient._make_api_call  # type: ignore[attr-defined]
    full_zones = {"us-east-1b"}

    def call(client: Any, operation: str, parameters: dict[str, Any]) -> Any:
        if operation == "RunInstances":
            requests.append(parameters)
            if parameters["Placement"]["AvailabilityZone"] in full_zones:
                raise ClientError({"Error": {"Code": "InsufficientInstanceCapacity", "Message": "full"}}, operation)
        return make_api_call(client, operation, parameters)

    monkeypatch.setattr(BaseClient, "_make_api_call", call)
    aws_run.create_ssh_keys(tmp_path)
    with aws_run.machines_for_run(ec2, "run", SPOT_CHOICES, tmp_path) as machines:
        machine = machines.wait_for_running_machine(machines.start_machine(45))
        assert machine.address
        full_zones |= prices.keys()
        with pytest.raises(aws_run.MachineUnavailable, match="no free c6gd.metal"):
            machines.start_machine(45)
    assert [item["Placement"]["AvailabilityZone"][-1] for item in requests] == ["b", "c", "b", "c", "a"]
    assert requests[0]["InstanceMarketOptions"] == {
        "MarketType": "spot",
        "SpotOptions": {
            "SpotInstanceType": "one-time",
            "InstanceInterruptionBehavior": "terminate",
            "MaxPrice": "2.4576",
        },
    }
    assert_nothing_is_left(ec2, machine_count=1)


def test_cleanup_continues_when_aws_forgot_a_machine(ec2: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    aws_run.create_ssh_keys(tmp_path)
    make_api_call = BaseClient._make_api_call  # type: ignore[attr-defined]
    forgotten: list[str] = []

    def call(client: Any, operation: str, parameters: dict[str, Any]) -> Any:
        if operation == "TerminateInstances" and set(parameters["InstanceIds"]) & set(forgotten):
            raise ClientError({"Error": {"Code": "InvalidInstanceID.NotFound", "Message": "unknown"}}, operation)
        return make_api_call(client, operation, parameters)

    with aws_run.machines_for_run(ec2, "run", CHOICES, tmp_path) as machines:
        ended, lost, _running = (machines.start_machine(45) for _ in range(3))
        aws_run.terminate_quietly(machines, ended)
        assert ended not in machines.machines_to_terminate
        ec2.terminate_instances(InstanceIds=[lost])
        forgotten += [ended, lost]
        monkeypatch.setattr(BaseClient, "_make_api_call", call)
    assert_nothing_is_left(ec2)


def test_unexpected_error_does_not_stop_other_machine_sets(
    ec2: Any, tmp_path: Path, make_run: MakeRun, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = make_run(SECONDS, source=RunSource.AWS_TRIAL)

    async def fake_machine_set(machine: SshMachine, number: int, *_: object) -> LoadedRun:
        if number == 0:
            raise KeyError("PublicIpAddress")
        return replace(run, measurements=[item for item in run.measurements if item.machine_set == number])

    monkeypatch.setattr(aws_run, "run_machine_set_on_aws", fake_machine_set)
    result = run_benchmarks_on_rented_machines(run.benchmark, run.description, CHOICES, tmp_path / "run")
    assert {item.machine_set for item in result.measurements} == {1, 2}
    assert result.description.finished is None
    assert_nothing_is_left(ec2)


def test_spot_price_by_zone_with_default_subnet(ec2: Any) -> None:
    prices = aws_run.spot_price_by_zone_with_default_subnet(ec2, SPOT_CHOICES)
    assert prices.keys() <= {subnet["AvailabilityZone"] for subnet in ec2.describe_subnets()["Subnets"]}
    assert all(price > 0 for price in prices.values())
    for subnet in ec2.describe_subnets()["Subnets"]:
        ec2.delete_subnet(SubnetId=subnet["SubnetId"])
    with pytest.raises(ValueError, match="no c6gd.metal spot machines in the default subnets of us-east-1"):
        aws_run.spot_price_by_zone_with_default_subnet(ec2, SPOT_CHOICES)


def test_short_connection_loss_does_not_stop_the_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    replies = iter(["", "running", "", "", "exited"])

    async def unreliable_program(*command: str, **environment: str) -> str:
        reply = next(replies)
        if not reply:
            raise RuntimeError("connection lost")
        return reply + "\n"

    monkeypatch.setattr(aws_run, "run_program", unreliable_program)
    monkeypatch.setattr(aws_run, "SECONDS_BETWEEN_CHECKS", 0)
    asyncio.run(aws_run.wait_for_benchmark_end(SshMachine("i-1", "192.0.2.1", tmp_path)))
    assert next(replies, None) is None


def test_official_run_rules(make_run: MakeRun, monkeypatch: pytest.MonkeyPatch) -> None:
    run = make_run(SECONDS, size="full", source=RunSource.AWS_PUBLISHED)
    planned = replace(run.description, random_value="", random_round=None, random_signature_hex=None)
    app = NixAppEnv(planned.app, planned.revision, planned.commit_time, "/nix/store/source")
    public = {"path": app.source_path, "lastModified": app.commit_time}

    def fake_nix(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        assert command[-1] == f"github:wavelens/nix-perf/{app.revision}"
        return subprocess.CompletedProcess(command, 0, json.dumps(public), "")

    monkeypatch.setattr("agent.__main__.subprocess.run", fake_nix)
    monkeypatch.setattr("agent.__main__.fetch_round_signature", lambda _: SIGNATURE)
    assert add_official_random_value(planned, run.benchmark, app) == run.description
    for changed_app, changes, message in (
        (app, {"revision": "abc-dirty"}, "committed code"),
        (app, {"app": "scheduler-gradient-chain"}, "all tools"),
        (app, {"size": "small"}, "size full"),
        (app, {"without_tools": ("hydra",)}, "left out hydra, but"),
        (app, {"app": "scheduler-gradient-chain", "without_tools": ("nix",)}, "all tools"),
        (replace(app, commit_time=1), {}, "don't match"),
        (replace(app, source_path="/nix/store/other"), {}, "don't match"),
    ):
        with pytest.raises(ValueError, match=message):
            add_official_random_value(replace(planned, **changes), run.benchmark, changed_app)
    future = int(time.time()) + 3600
    public["lastModified"] = future
    with pytest.raises(ValueError, match="becomes public in 1.0 hours"):
        add_official_random_value(planned, run.benchmark, replace(app, commit_time=future))
