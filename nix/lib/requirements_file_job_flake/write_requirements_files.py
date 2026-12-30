# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import hashlib
import sys
from pathlib import Path


def format_requirement(file_number: int, line_number: int) -> str:
    checksum = hashlib.sha256(f"{file_number}-{line_number}".encode()).hexdigest()
    version = f"{line_number % 10}.{line_number % 37}.{line_number % 11}"
    return f"package-{checksum[:16]}=={version} --hash=sha256:{checksum}\n"


output = Path(sys.argv[1])
file_count, lines_per_file = map(int, sys.argv[2:])
output.mkdir()
for file_number in range(file_count):
    lines = (format_requirement(file_number, line_number) for line_number in range(lines_per_file))
    (output / f"{file_number}.txt").write_text("".join(lines))
