# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import base64
import gzip
import io
import json
import random
import subprocess
import sys
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

MODIFICATION_TIME = 1577836800


def make_random_archive_and_hash(archive_path: Path, file_count: int, bytes_per_file: int) -> str:
    text = random.Random(str(archive_path.relative_to(archive_path.parents[2])))
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "source"
        source.mkdir()
        for number in range(file_count):
            (source / f"file-{number}").write_bytes(base64.b64encode(text.randbytes(bytes_per_file * 3 // 4)))
        command = ["nix-hash", "--type", "sha256", "--sri", str(source)]
        nar_hash = subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

        def set_fixed_metadata(entry: tarfile.TarInfo) -> tarfile.TarInfo:
            entry.uid = entry.gid = 0
            entry.uname = entry.gname = "root"
            entry.mode = 0o755 if entry.isdir() else 0o644
            entry.mtime = MODIFICATION_TIME
            return entry

        content = io.BytesIO()
        with tarfile.open(fileobj=content, mode="w") as archive:
            archive.add(source, "source", filter=set_fixed_metadata)
    archive_path.write_bytes(gzip.compress(content.getvalue(), mtime=0))
    return nar_hash


def write_flake(flake_directory: Path, archive_urls_and_hashes: dict[str, tuple[str, str]]) -> None:
    flake_directory.mkdir(parents=True)
    inputs = " ".join(
        f'{name} = {{ url = "{url}"; flake = false; }};' for name, (url, _) in archive_urls_and_hashes.items()
    )
    (flake_directory / "flake.nix").write_text(
        f"{{ inputs = {{ {inputs} }}; outputs = inputs: import ./packages.nix inputs; }}\n"
    )
    nodes: dict[str, Any] = {
        name: {
            "flake": False,
            "locked": {
                "type": "tarball",
                "url": url,
                "narHash": nar_hash,
                "lastModified": MODIFICATION_TIME,
            },
            "original": {"type": "tarball", "url": url},
        }
        for name, (url, nar_hash) in archive_urls_and_hashes.items()
    }
    nodes["root"] = {"inputs": {name: name for name in archive_urls_and_hashes}} if archive_urls_and_hashes else {}
    lock_file = {"nodes": nodes, "root": "root", "version": 7}
    (flake_directory / "flake.lock").write_text(json.dumps(lock_file, indent=2, sort_keys=True) + "\n")


def main() -> None:
    settings = json.loads(sys.argv[1])
    flakes, archives = Path(sys.argv[2]), Path(sys.argv[3])
    for round_number in range(settings["roundCount"]):
        for repository_name, input_count in settings["inputCountsByRepo"].items():
            folder = Path(str(round_number)) / repository_name
            (archives / folder).mkdir(parents=True)
            half_input_count = input_count // 2
            input_names = [f"input-{number}" for number in range(input_count)]
            archive_names = [*input_names, *(f"updated-{name}" for name in input_names[:half_input_count])]
            with ThreadPoolExecutor() as threads:
                hashes = threads.map(
                    lambda name, folder=folder: make_random_archive_and_hash(
                        archives / folder / f"{name}.tar.gz", settings["filesPerInput"], settings["bytesPerFile"]
                    ),
                    archive_names,
                )
                urls = [f"{settings['archiveServerUrl']}/{folder}/{name}.tar.gz" for name in archive_names]
                archives_by_input = list(zip(urls, hashes, strict=True))
            unchanged, updated = archives_by_input[:input_count], archives_by_input[input_count:]
            write_flake(flakes / folder, dict(zip(input_names, unchanged, strict=True)))
            write_flake(
                flakes / folder / "half_updated_inputs",
                dict(zip(input_names, updated + unchanged[half_input_count:], strict=True)),
            )


main()
