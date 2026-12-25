# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import base64
import hashlib
import io
import json
import subprocess
from collections.abc import Generator
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws
from moto.ebs.models import ebs_backends

from agent import aws_ami_upload
from agent.aws_ami_upload import SNAPSHOT_PART_BYTES, get_or_upload_nixos_image

REGION = "us-gov-west-1"
STORE_PATH = "/nix/store/example-nixos-image"
FIRST_PART = b"a" * SNAPSHOT_PART_BYTES
LAST_PART = b"end"


@pytest.fixture
def ec2(monkeypatch: pytest.MonkeyPatch) -> Generator[Any]:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        yield boto3.client("ec2", region_name=REGION)


@pytest.fixture
def downloads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    found: list[str] = []

    def fake_hydra(request: Any, timeout: int) -> io.BytesIO:
        system = request.full_url.split("/")[-2].removeprefix("nixos.amazonImage.")
        build = {"nixname": f"nixos-image-{system}", "buildoutputs": {"out": {"path": STORE_PATH}}}
        return io.BytesIO(json.dumps(build).encode())

    def fake_program(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        if command[0] == "nix-store":
            assert command[2] == STORE_PATH
            found.append(command[2])
            information = Path(command[-1]) / "nix-support/image-info.json"
            information.parent.mkdir(parents=True)
            information.write_text(json.dumps({"file": "disk.vhd", "boot_mode": "uefi"}))
        else:
            assert command[:5] == ["qemu-img", "convert", "-O", "raw", "disk.vhd"]
            Path(command[-1]).write_bytes(FIRST_PART + bytes(2 * SNAPSHOT_PART_BYTES) + LAST_PART)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(aws_ami_upload, "urlopen", fake_hydra)
    monkeypatch.setattr(aws_ami_upload.subprocess, "run", fake_program)
    return found


def own_snapshots(ec2: Any) -> list[str]:
    snapshots = ec2.describe_snapshots(Filters=[{"Name": "tag:Project", "Values": ["nix-perf"]}])["Snapshots"]
    return [snapshot["SnapshotId"] for snapshot in snapshots]


def test_uploaded_image_has_all_data_and_the_right_settings(
    ec2: Any, downloads: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    requests: dict[str, dict[str, Any]] = {}
    make_client = boto3.Session.client

    def recording_client(session: boto3.Session, name: Any, **options: Any) -> Any:
        client: Any = make_client(session, name, **options)
        client.meta.events.register(
            "before-parameter-build", lambda params, model, **_: requests.update({model.name: dict(params)})
        )
        return client

    monkeypatch.setattr(boto3.Session, "client", recording_client)
    image = get_or_upload_nixos_image("c6gd.metal", REGION)

    [snapshot] = own_snapshots(ec2)
    stored = ebs_backends["123456789012"][REGION].snapshots[snapshot]
    zeros = bytes(SNAPSHOT_PART_BYTES)
    parts = [FIRST_PART, zeros, zeros, LAST_PART.ljust(SNAPSHOT_PART_BYTES, b"\0")]
    assert stored.status == "completed"
    assert stored.volume_size == 1
    assert sorted(int(index) for index in stored.blocks) == list(range(len(parts)))
    digests = [hashlib.sha256(part).digest() for part in parts]
    for index, block in stored.blocks.items():
        assert block.checksum == base64.b64encode(digests[int(index)]).decode()
    assert requests["CompleteSnapshot"]["ChangedBlocksCount"] == len(parts)
    combined = hashlib.sha256(b"".join(digests)).digest()
    assert requests["CompleteSnapshot"]["Checksum"] == base64.b64encode(combined).decode()
    assert requests["RegisterImage"]["BootMode"] == "uefi"
    assert requests["RegisterImage"]["BlockDeviceMappings"][0]["Ebs"]["SnapshotId"] == snapshot
    assert requests["RegisterImage"]["Architecture"] == "arm64"
    assert [item["ImageId"] for item in ec2.describe_images(Owners=["self"])["Images"]] == [image]


def test_second_upload_returns_the_same_image(ec2: Any, downloads: list[str]) -> None:
    arm_image = get_or_upload_nixos_image("c6gd.metal", REGION)
    assert get_or_upload_nixos_image("c6gd.metal", REGION) == arm_image
    assert len(downloads) == 1
    assert get_or_upload_nixos_image("m6id.metal", REGION) != arm_image
    assert len(own_snapshots(ec2)) == 2


@pytest.mark.parametrize("error", [RuntimeError("connection lost"), KeyboardInterrupt()])
def test_snapshot_is_removed_after_an_error(
    ec2: Any, downloads: list[str], monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    def broken_upload(*_: object) -> None:
        assert len(own_snapshots(ec2)) == 1
        raise error

    monkeypatch.setattr(aws_ami_upload, "upload_disk_block", broken_upload)
    with pytest.raises(type(error)):
        get_or_upload_nixos_image("c6gd.metal", REGION)
    assert own_snapshots(ec2) == []
    assert ec2.describe_images(Owners=["self"])["Images"] == []


def test_failed_cleanup_names_the_snapshot(
    ec2: Any, downloads: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def upload_with_missing_snapshot(ebs: Any, snapshot: str, raw_file: Path) -> None:
        ec2.delete_snapshot(SnapshotId=snapshot)
        raise RuntimeError("connection lost")

    monkeypatch.setattr(aws_ami_upload, "upload_disk_blocks_and_complete_snapshot", upload_with_missing_snapshot)
    with pytest.raises(RuntimeError, match="connection lost"):
        get_or_upload_nixos_image("c6gd.metal", REGION)
    assert "did not delete the snapshot snap-" in capsys.readouterr().err
