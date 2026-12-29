# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import base64
import hashlib
import json
import sys
from pathlib import Path


def create_package(number: int) -> tuple[str, dict[str, str]]:
    checksum = hashlib.sha512(str(number).encode()).digest()
    name = f"package-{checksum.hex()[:8]}"
    version = f"{number % 10}.{number % 37}.{number % 11}"
    return f"node_modules/{name}", {
        "version": version,
        "resolved": f"https://registry.npmjs.org/{name}/-/{name}-{version}.tgz",
        "integrity": f"sha512-{base64.b64encode(checksum).decode()}",
        "license": "MIT",
    }


def create_lock_file(package_count: int) -> str:
    packages = dict(map(create_package, range(package_count)))
    return json.dumps({"name": "project", "lockfileVersion": 3, "packages": packages}, indent=2)


output, size_bytes = Path(sys.argv[1]), int(sys.argv[2])
bytes_per_package = (len(create_lock_file(1000)) - len(create_lock_file(0))) / 1000
output.write_text(create_lock_file(max(1, round(size_bytes / bytes_per_package))))
