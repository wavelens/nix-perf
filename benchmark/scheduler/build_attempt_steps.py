# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from dataclasses import dataclass

BUILD_ATTEMPT_LOG = "/run/build-attempts"


@dataclass
class BuildAttempt:
    package: str
    builder: str
    cores: int
    start: float
    end: float | None


def read_build_attempts() -> list[BuildAttempt]:
    attempts: list[BuildAttempt] = []
    for builder in running_vms_for_machine_name("builder"):
        builder.require_unit_state("build-process-log.service")
        running: dict[str, BuildAttempt] = {}
        for line in builder.succeed(f"cat {BUILD_ATTEMPT_LOG}").splitlines():
            package, event, seconds, cores = line.split()
            if event == "start":
                running[package] = BuildAttempt(package, builder.name, int(cores), float(seconds), None)
                attempts.append(running[package])
            elif package in running:
                running[package].end = float(seconds)
    return attempts
