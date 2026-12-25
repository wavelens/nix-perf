# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
import os
import subprocess
import sys
import tempfile
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

import boto3
from botocore.config import Config

from agent.aws_run import MACHINE_TYPES, get_hourly_price

NIXOS_HYDRA_JOBSET = "nixos/release-26.11"
SNAPSHOT_PART_BYTES = 512 * 1024
SIMULTANEOUS_PART_UPLOADS = 32
SNAPSHOT_IMAGE_WAIT_SETTINGS = {"Delay": 15, "MaxAttempts": 240}
BOOT_DEVICE_NAME = "/dev/xvda"


def fetch_latest_nixos_image(nix_system: str) -> tuple[str, str]:
    url = f"https://hydra.nixos.org/job/{NIXOS_HYDRA_JOBSET}/nixos.amazonImage.{nix_system}/latest-finished"
    with urlopen(Request(url, headers={"Accept": "application/json"}), timeout=60) as reply:
        build = json.load(reply)
    return f"nix-perf/{build['nixname']}", build["buildoutputs"]["out"]["path"]


def download_and_convert_nixos_image(store_path: str, directory: Path) -> tuple[Path, str]:
    download = directory / "nixos-image"
    subprocess.run(
        ["nix-store", "--realise", store_path, "--add-root", str(download)], check=True, stdout=subprocess.DEVNULL
    )
    info = json.loads((download / "nix-support/image-info.json").read_text())
    raw_file = directory / "nixos.raw"
    subprocess.run(["qemu-img", "convert", "-O", "raw", info["file"], str(raw_file)], check=True)
    return raw_file, info["boot_mode"]


def upload_disk_block(ebs: Any, snapshot: str, disk: int, index: int) -> bytes:
    data = os.pread(disk, SNAPSHOT_PART_BYTES, index * SNAPSHOT_PART_BYTES).ljust(SNAPSHOT_PART_BYTES, b"\0")
    digest = sha256(data).digest()
    ebs.put_snapshot_block(
        SnapshotId=snapshot,
        BlockIndex=index,
        BlockData=data,
        DataLength=len(data),
        Checksum=b64encode(digest).decode(),
        ChecksumAlgorithm="SHA256",
    )
    return digest


def upload_disk_blocks_and_complete_snapshot(ebs: Any, snapshot: str, raw_file: Path) -> None:
    block_count = -(-raw_file.stat().st_size // SNAPSHOT_PART_BYTES)
    with raw_file.open("rb") as disk, ThreadPoolExecutor(SIMULTANEOUS_PART_UPLOADS) as threads:
        upload = partial(upload_disk_block, ebs, snapshot, disk.fileno())
        # AWS can return random data for missing blocks in an encrypted snapshot, so this also uploads blocks of only zeros.
        digests = list(threads.map(upload, range(block_count)))
    ebs.complete_snapshot(
        SnapshotId=snapshot,
        ChangedBlocksCount=len(digests),
        Checksum=b64encode(sha256(b"".join(digests)).digest()).decode(),
        ChecksumAlgorithm="SHA256",
        ChecksumAggregationMethod="LINEAR",
    )


def get_or_upload_nixos_image(machine_type: str, region: str) -> str:
    get_hourly_price(machine_type, region)
    machine = MACHINE_TYPES[machine_type]
    session = boto3.Session(region_name=region)
    ec2: Any = session.client("ec2")
    name, store_path = fetch_latest_nixos_image(machine.nix_system)
    existing = ec2.describe_images(Owners=["self"], Filters=[{"Name": "name", "Values": [name]}])["Images"]
    if existing:
        image: str = existing[0]["ImageId"]
    else:
        with tempfile.TemporaryDirectory(prefix="nix-perf-image-") as directory:
            print(f"Downloading {name}", flush=True)
            raw_file, boot_mode = download_and_convert_nixos_image(store_path, Path(directory))
            print(f"Uploading {name} to {region}", flush=True)
            image = upload_disk_and_register_image(session, name, raw_file, boot_mode, machine.image_architecture)
    ec2.get_waiter("image_available").wait(ImageIds=[image], WaiterConfig=SNAPSHOT_IMAGE_WAIT_SETTINGS)
    return image


def upload_disk_and_register_image(
    session: boto3.Session, name: str, raw_file: Path, boot_mode: str, architecture: str
) -> str:
    ec2: Any = session.client("ec2")
    connections = Config(
        max_pool_connections=SIMULTANEOUS_PART_UPLOADS, retries={"mode": "standard", "max_attempts": 10}
    )
    ebs: Any = session.client("ebs", config=connections)
    tags = [{"Key": "Name", "Value": name}, {"Key": "Project", "Value": "nix-perf"}]
    gibibytes = -(-raw_file.stat().st_size // 1024**3)
    snapshot: str = ebs.start_snapshot(VolumeSize=gibibytes, Description=name, Tags=tags)["SnapshotId"]
    try:
        upload_disk_blocks_and_complete_snapshot(ebs, snapshot, raw_file)
        ec2.get_waiter("snapshot_completed").wait(SnapshotIds=[snapshot], WaiterConfig=SNAPSHOT_IMAGE_WAIT_SETTINGS)
        return str(
            ec2.register_image(
                Name=name,
                Architecture=architecture,
                BootMode=boot_mode,
                RootDeviceName=BOOT_DEVICE_NAME,
                BlockDeviceMappings=[
                    {
                        "DeviceName": BOOT_DEVICE_NAME,
                        "Ebs": {"SnapshotId": snapshot, "VolumeType": "gp3", "DeleteOnTermination": True},
                    }
                ],
                VirtualizationType="hvm",
                EnaSupport=True,
                SriovNetSupport="simple",
                ImdsSupport="v2.0",
                TagSpecifications=[{"ResourceType": "image", "Tags": tags}],
            )["ImageId"]
        )
    except BaseException:
        try:
            ec2.delete_snapshot(SnapshotId=snapshot)
        except BaseException as error:
            print(
                f"error: AWS did not delete the snapshot {snapshot} in {session.region_name} and charges for it: {error}\n"
                "Repeat the command to use the snapshot if its image exists. Otherwise delete the snapshot yourself.",
                file=sys.stderr,
            )
        raise
