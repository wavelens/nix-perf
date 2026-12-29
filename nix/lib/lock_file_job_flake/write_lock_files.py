# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def hash_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def package_name(file_number: int, number: int) -> str:
    return f"package-{hash_text(f'{file_number}-{number}')[:8]}"


def create_packages(file_number: int, package_count: int) -> list[dict[str, Any]]:
    project = {"name": f"project-{file_number}", "version": "initial", "dependencies": [package_name(file_number, 0)]}
    return [project] + [
        {
            "name": package_name(file_number, number),
            "version": f"{number % 10}.{number % 37}.{number % 11}",
            "source": "registry+https://github.com/rust-lang/crates.io-index",
            "checksum": hash_text(f"checksum-{file_number}-{number}"),
            "dependencies": [
                package_name(file_number, (number * 7 + offset) % package_count) for offset in range(number % 9)
            ],
        }
        for number in range(package_count)
    ]


def format_toml_package(package: dict[str, Any]) -> str:
    lines = ["[[package]]"]
    lines += [f'{key} = "{value}"' for key, value in package.items() if key != "dependencies"]
    if package["dependencies"]:
        lines += ["dependencies = [", *(f' "{name}",' for name in package["dependencies"]), "]"]
    return "\n".join(lines) + "\n"


output = Path(sys.argv[1])
settings = json.loads(sys.argv[2])
output.mkdir()
for index in range(settings["lockFileCount"]):
    packages = create_packages(index, settings["packagesPerLockFile"])
    (output / f"{index}.lock").write_text("version = 4\n\n" + "\n".join(map(format_toml_package, packages)))
