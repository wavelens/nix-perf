# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import os
import platform
from pathlib import Path


def read_first_line(path: str) -> str | None:
    try:
        return Path(path).read_text().splitlines()[0].strip()
    except (OSError, IndexError):
        return None


def collect_machine_facts() -> dict[str, object]:
    cpu_lines = Path("/proc/cpuinfo").read_text().splitlines()
    model = next((line.partition(":")[2].strip() for line in cpu_lines if line.startswith("model name")), None)
    return {
        "machine_type": read_first_line("/sys/devices/virtual/dmi/id/product_name"),
        "cpu_model": model or read_first_line("/sys/devices/virtual/dmi/id/processor_version") or platform.machine(),
        "architecture": platform.machine(),
        "cpu_threads": os.cpu_count(),
        "memory_gib": round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30),
        "kernel": platform.release(),
        "cpu_frequency_governor": read_first_line("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
        "load_average_at_start": round(os.getloadavg()[0], 2),
    }
