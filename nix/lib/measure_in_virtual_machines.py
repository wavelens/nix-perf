# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import code
import datetime as dt
import json
import os
import re
import readline
import shlex
import signal
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

FLAKE_URLS = {name: f"git://client/{name}" for name in REPOSITORY_NAMES}
REPOSITORIES_DIRECTORY = "/srv/git"

saved_metrics: dict[str, float] = {}


def save_metric_value(metric: str, value: float) -> None:
    saved_metrics[metric] = value


@contextmanager
def save_elapsed_seconds(metric: str) -> Generator[None]:
    start = time.monotonic()
    yield
    save_metric_value(metric, time.monotonic() - start)


def wait_for_condition[T](condition: Callable[[], T | None]) -> T:
    start = time.monotonic()
    while not (value := condition()):
        # Increasing pauses keep errors below 1% and stay within the Gradient limit of 5 requests per second.
        time.sleep(min(10, max(0.1, 0.01 * (time.monotonic() - start))))
    return value


def running_vms_for_machine_name(machine_name: str) -> list[Any]:
    return [vm for vm in machines_qemu if re.fullmatch(rf"{re.escape(machine_name)}\d*", vm.name)]


def call_api_from_vm(url: str, method: str = "GET", body: Any = None, headers: dict[str, str] | None = None) -> Any:
    command = ["curl", "--fail", "--silent", "--show-error", "--cookie", "cookies", "--cookie-jar", "cookies"]
    command += ["--request", method, "--header", "Accept: application/json"]
    for name, value in (headers or {}).items():
        command += ["--header", f"{name}: {value}"]
    if body is not None:
        command += ["--header", "Content-Type: application/json", "--data", json.dumps(body)]
    reply = client.succeed(shlex.join([*command, url]))
    return json.loads(reply) if reply.strip() else None


def create_client_git_repository(repository_name: str, flake_directory: str, system: str, selected_input: str) -> None:
    inputs = {"input": f"{selected_input}-{repository_name}", "shared_input": selected_input}
    selected = shlex.quote(json.dumps({**inputs, "system": system}))
    repository = f"{REPOSITORIES_DIRECTORY}/{repository_name}"
    git = f"git -C {repository} -c user.name=client -c user.email=client@localhost"
    client.succeed(
        f"cp -rT --no-preserve=mode {flake_directory} {repository}",
        f"echo {selected} > {repository}/benchmark.json",
        f"{git} init --quiet --initial-branch=main && {git} add --all",
        "GIT_AUTHOR_DATE=2000-01-01T00:00:00Z GIT_COMMITTER_DATE=2000-01-01T00:00:00Z "
        f"{git} commit --quiet --message=flake",
        f"chown -R git:git {repository}",
    )


def get_qemu_thread_ids(machine: Any) -> list[int]:
    virtual_cpus = machine.qmp_client.send("query-cpus-fast")["return"]
    return [int(task.name) for task in Path(f"/proc/{virtual_cpus[0]['thread-id']}/task").iterdir()]


def restrict_vm_to_cpu_threads(machine: Any, cpu_threads: list[int]) -> None:
    # The second pass also covers threads that started during the first one.
    for thread in [*get_qemu_thread_ids(machine), *get_qemu_thread_ids(machine)]:
        with suppress(ProcessLookupError):
            os.sched_setaffinity(thread, cpu_threads)


def check_thread_cpu_affinity(cpu_threads: dict[str, list[int]]) -> None:
    for machine in machines_qemu:
        for thread in get_qemu_thread_ids(machine) if machine.name in cpu_threads else []:
            with suppress(ProcessLookupError):
                used = os.sched_getaffinity(thread)
                assert used <= set(cpu_threads[machine.name]), f"{machine.name} also used the CPU threads {used}"


def run_vm_measurements(
    steps: dict[str, Callable[[str], None]], flake_directory: str | None, system: str, timeout_seconds: int
) -> None:
    request = json.loads(Path(os.environ["NIX_PERF_REQUEST"]).read_text())
    result: dict[str, Any] = {"metrics": saved_metrics, "failure": None, "machines": {}}

    def stop_at_time_limit(*_: object) -> None:
        raise TimeoutError(f"reached the time limit of {timeout_seconds} seconds")

    for machine in machines_qemu:
        machine.start()
        if machine.name in request["cpu_threads"]:
            restrict_vm_to_cpu_threads(machine, request["cpu_threads"][machine.name])

    for machine in machines_qemu:
        machine.wait_for_unit("multi-user.target", timeout=dt.timedelta(minutes=5))
        result["machines"][machine.name] = {
            "kernel": machine.succeed("uname -r").strip(),
            "nixos_system": machine.succeed("readlink -f /run/current-system").strip(),
        }

    if flake_directory is not None:
        for repository_name in REPOSITORY_NAMES:
            create_client_git_repository(repository_name, flake_directory, system, request["input"])
    if request["open_shell"]:
        readline.parse_and_bind("tab: complete")
        code.interact("The machines are ready. All functions of the tool and the test are available.", local=globals())
        return
    signal.signal(signal.SIGALRM, stop_at_time_limit)
    steps["check_cpu_cores"] = lambda _: check_thread_cpu_affinity(request["cpu_threads"])
    for name, step in steps.items():
        signal.alarm(timeout_seconds)
        try:
            step(request["input"])
        except Exception as error:
            result["failure"] = f"{name}: {type(error).__name__}: {error}"[:4000]
            break
        finally:
            signal.alarm(0)

    Path(request["directory"], "result.json").write_text(json.dumps(result))
