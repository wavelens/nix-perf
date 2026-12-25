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
from typing import Any

import boto3
import pytest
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
    monkeypatch.setattr(aws_run, "check_cpu_core_quota", lambda quotas, needed, region: None)
    monkeypatch.setattr(aws_run, "SECONDS_BETWEEN_CHECKS", 0)
    with mock_aws():
        client = boto3.client("ec2", region_name=CHOICES.region)
        for version in ("26.05", "26.11"):
            register_arm_image(client, f"nixos/{version}")
        yield client


def states_of_machines(ec2: Any) -> list[str]:
    return [item["State"]["Name"] for group in ec2.describe_instances()["Reservations"] for item in group["Instances"]]


def assert_nothing_is_left(ec2: Any) -> None:
    assert states_of_machines(ec2) == ["terminated"] * 3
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
    assert "RuntimeMaxSec=" in started[0]
    assert_nothing_is_left(ec2)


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
        await asyncio.sleep(0.1)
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
    with aws_run.temporary_machines(ec2, "run", CHOICES, 3, 45, tmp_path) as machines:
        group = next(item for item in ec2.describe_security_groups()["SecurityGroups"] if item["GroupName"] == "run")
        assert len(machines) == 3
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
    with aws_run.temporary_machines(govcloud, "run", own, 1, 45, tmp_path):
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
        def get_service_quota(self, **_: str) -> dict[str, dict[str, float]]:
            return {"Quota": {"Value": 32.0}}

    with pytest.raises(ValueError, match="needs 64 vCPUs"):
        aws_run.check_cpu_core_quota(Quotas(), 64, "us-east-1")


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
        (replace(app, commit_time=1), {}, "don't match"),
        (replace(app, source_path="/nix/store/other"), {}, "don't match"),
    ):
        with pytest.raises(ValueError, match=message):
            add_official_random_value(replace(planned, **changes), run.benchmark, changed_app)
    now = int(time.time())
    public["lastModified"] = now
    with pytest.raises(ValueError, match="becomes public in 24"):
        add_official_random_value(planned, run.benchmark, replace(app, commit_time=now))
