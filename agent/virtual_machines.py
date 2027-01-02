# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import asyncio
import json
import os
import shutil
import signal
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from agent.benchmark_definition import MachineResources

VM_START_LIMIT_SECONDS = 900
LONGEST_TEMPORARY_DIRECTORY = 50

CpuThreads = Mapping[str, Sequence[int]]


@dataclass(frozen=True)
class MeasurementResult:
    metrics: Mapping[str, object]
    failure: str | None
    machines: Mapping[str, Mapping[str, str]]
    feature_errors: Mapping[str, str | None] = field(default_factory=dict)
    feature_partial_reasons: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CpuAssignment:
    machines: CpuThreads
    remaining_threads: Sequence[int]


def check_virtualisation_usable(devices: Sequence[Path] = (Path("/dev/kvm"), Path("/dev/net/tun"))) -> None:
    for device in devices:
        if not os.access(device, os.R_OK | os.W_OK):
            raise RuntimeError(f"The virtual machines need read and write access to {device}.")
    if len(tempfile.gettempdir()) > LONGEST_TEMPORARY_DIRECTORY:
        raise RuntimeError(
            f"The path {tempfile.gettempdir()} is too long for the sockets of the virtual machines. "
            f"Set TMPDIR to a path with at most {LONGEST_TEMPORARY_DIRECTORY} characters."
        )


def read_physical_cpu_cores(cpu_directory: Path = Path("/sys/devices/system/cpu")) -> list[tuple[int, ...]]:
    usable = os.sched_getaffinity(0)
    cores = set()
    for thread in usable:
        path = cpu_directory / f"cpu{thread}/topology/thread_siblings_list"
        if not path.exists():
            raise ValueError(f"The physical CPU cores are unknown, because {path} does not exist.")
        siblings = path.read_text().strip()
        threads: set[int] = set()
        for part in siblings.split(","):
            first, _, last = part.partition("-")
            threads.update(range(int(first), int(last or first) + 1))
        cores.add(tuple(sorted(threads & usable)))
    return sorted(cores)


def assign_physical_cpu_cores(
    machines: Mapping[str, MachineResources], cores: Sequence[tuple[int, ...]], parallel_measurements: int
) -> list[CpuAssignment]:
    cores_per_vm = {name: machine.cpu_cores for machine in machines.values() for name in machine.vm_names}
    needed = parallel_measurements * sum(cores_per_vm.values())
    if needed >= len(cores):
        raise ValueError(f"The virtual machines need {needed + 1} physical CPU cores, but only {len(cores)} are usable.")
    remaining = tuple(thread for core in cores[: len(cores) - needed] for thread in core)
    dedicated = iter(cores[len(cores) - needed :])
    return [
        CpuAssignment(
            {name: [next(dedicated)[0] for _ in range(count)] for name, count in sorted(cores_per_vm.items())},
            remaining,
        )
        for _ in range(parallel_measurements)
    ]


def write_request(
    directory: Path, selected_input: str, cpu_threads: CpuThreads, open_shell: bool = False, test_mode: bool = False
) -> dict[str, str]:
    request = {
        "directory": str(directory),
        "input": selected_input,
        "cpu_threads": dict(cpu_threads),
        "open_shell": open_shell,
        "test_mode": test_mode,
    }
    (directory / "request.json").write_text(json.dumps(request))
    return {
        **os.environ,
        "NIX_PERF_REQUEST": str(directory / "request.json"),
        "TMPDIR": str(directory),
        "XDG_RUNTIME_DIR": str(directory),
    }


async def kill_test_driver_group(process: asyncio.subprocess.Process) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    await process.wait()


async def measure_input(
    start_program: str,
    selected_input: str,
    cpu_assignment: CpuAssignment | None,
    limit_seconds: float,
    log_path: Path,
    test_mode: bool = False,
) -> MeasurementResult:
    directory = Path(tempfile.mkdtemp(prefix="nix-perf-"))
    command = [start_program, "--output_directory", str(directory)]
    if cpu_assignment is not None:
        command = ["taskset", "--cpu-list", ",".join(map(str, cpu_assignment.remaining_threads)), *command]
    try:
        cpu_threads = cpu_assignment.machines if cpu_assignment else {}
        environment = write_request(directory, selected_input, cpu_threads, test_mode=test_mode)
        with log_path.open("wb") as log:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                env=environment,
                start_new_session=True,
            )
            try:
                async with asyncio.timeout(limit_seconds + VM_START_LIMIT_SECONDS):
                    await process.wait()
            except TimeoutError:
                return MeasurementResult({}, f"The virtual machines did not stop in time. See logs/{log_path.name}.", {})
            finally:
                await kill_test_driver_group(process)
        result = directory / "result.json"
        if not result.exists():
            return MeasurementResult({}, f"The virtual machines gave no result. See logs/{log_path.name}.", {})
        return MeasurementResult(**json.loads(result.read_text()))
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def measure_with_shell(start_program: str, selected_input: str, test_mode: bool = False) -> None:
    check_virtualisation_usable()
    with tempfile.TemporaryDirectory(prefix="nix-perf-") as name:
        environment = write_request(Path(name), selected_input, {}, open_shell=True, test_mode=test_mode)
        subprocess.run([start_program, "--output_directory", name], env=environment, check=False)
