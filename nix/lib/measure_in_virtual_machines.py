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
from functools import partial
from pathlib import Path
from typing import Any

FLAKE_URLS = {name: f"git://client/{name}" for name in REPOSITORY_NAMES}
REPOSITORIES_DIRECTORY = "/srv/git"
API_REPLY_FILE = "api-reply"

# The test mode (`--test-mode`) only shows whether a whole run works. Its values are not benchmark results.
TEST_MODE: bool = json.loads(Path(os.environ["NIX_PERF_REQUEST"]).read_text()).get("test_mode", False)

saved_metrics: dict[str, float] = {}
saved_feature_errors: dict[str, str | None] = {}
saved_feature_partial_reasons: dict[str, str] = {}


MEMORY_USE_FILE = "/run/memory-use-kib"
# Waiting with read starts no process, so an idle machine stays idle during the recording.
RECORD_MEMORY_USE_SCRIPT = f"""
exec {{empty_input}}<> <(:)
while ! read -r -t 0.05 -u $empty_input; do
  while read -r name value _; do
    case $name in
      AnonPages:) process_memory=$value ;;
      Shmem:) shared_memory=$value ;;
    esac
  done < /proc/meminfo
  echo $((process_memory + shared_memory))
done > {MEMORY_USE_FILE}
"""


def clean_result_text(text: str) -> str:
    without_terminal_codes = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    return re.sub(r"eyJ[\w-]+\.[\w-]+\.[\w-]+", "[login token]", without_terminal_codes)


class ToolFailure(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(clean_result_text(reason).strip()[-2000:])


def run_client_command_with_timeout(command: str, timeout_seconds: float) -> str:
    limited = f"timeout {timeout_seconds} bash -c {shlex.quote(f'set -o pipefail; {command}')} 2> /tmp/tool-errors"
    status, output = client.execute(limited)
    if status == 124:
        raise ToolFailure(f"no result after {timeout_seconds} seconds")
    if status != 0:
        raise ToolFailure(client.succeed("cat /tmp/tool-errors") or f"exit status {status}")
    return str(output)


def measured_rounds(count: int) -> int:
    """How often a test repeats its measured part: one round is enough to show whether it works."""
    return 1 if TEST_MODE else count


def save_metric_value(metric: str, value: float) -> None:
    saved_metrics[metric] = value


def save_feature_support(feature: str, error: str | None, partial_reason: str | None = None) -> None:
    saved_feature_errors[feature] = error
    if partial_reason is not None:
        saved_feature_partial_reasons[feature] = partial_reason


@contextmanager
def save_elapsed_seconds(metric: str) -> Generator[None]:
    start = time.monotonic()
    yield
    save_metric_value(metric, time.monotonic() - start)


def wait_for_condition[T](condition: Callable[[], T | None], timeout_seconds: float = float("inf")) -> T:
    start = time.monotonic()
    while not (value := condition()):
        if time.monotonic() - start > timeout_seconds:
            raise TimeoutError(f"no result after {timeout_seconds} seconds")
        # Pauses grow with the waiting time, so the measured time is at most 1% too long, or 0.1 seconds.
        time.sleep(min(10, max(0.1, 0.01 * (time.monotonic() - start))))
    return value


def running_vms_for_machine_name(machine_name: str) -> list[Any]:
    return [vm for vm in machines_qemu if vm.booted and re.fullmatch(rf"{re.escape(machine_name)}\d*", vm.name)]


def start_background_script(vm: Any, unit: str, script: str, output_file: str) -> None:
    vm.succeed(
        f"rm --force {output_file}",
        f"systemd-run --quiet --collect --unit={unit} --setenv=PATH=/run/current-system/sw/bin"
        f" /run/current-system/sw/bin/bash -c {shlex.quote(script)}",
    )
    vm.wait_until_succeeds(f"test -s {output_file}", timeout=60)


def read_vm_cpu_time_ms(vm: Any) -> float:
    user, nice, system, _, _, interrupts, soft_interrupts = vm.succeed("head -1 /proc/stat").split()[1:8]
    ticks = sum(map(int, (user, nice, system, interrupts, soft_interrupts)))
    return ticks * 1000 / int(vm.succeed("getconf CLK_TCK"))


def sum_vm_cpu_time_seconds() -> float:
    return sum(map(read_vm_cpu_time_ms, machines_qemu)) / 1000


def set_vm_clocks_to_host(vms: list[Any]) -> None:
    def set_clock_and_check_difference(vm: Any) -> bool:
        vm.succeed(f"date --set=@{time.time()}")
        before = time.time()
        vm_time = float(vm.succeed("date +%s.%N"))
        after = time.time()
        return after - before < 0.03 and before - 0.02 < vm_time < after

    for vm in vms:
        wait_for_condition(partial(set_clock_and_check_difference, vm), timeout_seconds=60)


def is_vm_idle(cpu_ms: list[float], count_steady_cpu_as_idle: bool) -> bool:
    last_30_seconds = cpu_ms[-6:]
    lowest = min(last_30_seconds)
    is_steady = len(last_30_seconds) == 6 and lowest < 1500 and max(last_30_seconds) - lowest < 500
    return cpu_ms[-1] < 500 or (count_steady_cpu_as_idle and is_steady)


def sync_and_wait_for_vms_idle(vms: list[Any], count_steady_cpu_as_idle: bool = True) -> None:
    for vm in vms:
        vm.succeed("sync")
    vm_cpu_ms_intervals: dict[str, list[float]] = {vm.name: [] for vm in vms}
    start = time.monotonic()
    while time.monotonic() - start < 600:
        cpu_starts = [read_vm_cpu_time_ms(vm) for vm in vms]
        time.sleep(5)
        for vm, cpu_start in zip(vms, cpu_starts, strict=True):
            vm_cpu_ms_intervals[vm.name].append(read_vm_cpu_time_ms(vm) - cpu_start)
        if all(is_vm_idle(cpu_ms, count_steady_cpu_as_idle) for cpu_ms in vm_cpu_ms_intervals.values()):
            return
    last_interval = {name: round(cpu_ms[-1]) for name, cpu_ms in vm_cpu_ms_intervals.items()}
    raise TimeoutError(
        "The virtual machine was not idle after 600 seconds."
        f" The last 5-second interval used the following CPU time in milliseconds. {last_interval}"
    )


def start_memory_log_and_return_initial_use(vm: Any) -> int:
    start_background_script(vm, "record-memory-use", RECORD_MEMORY_USE_SCRIPT, MEMORY_USE_FILE)
    return int(vm.succeed(f"head -n 1 {MEMORY_USE_FILE}"))


def stop_memory_recording(vm: Any) -> list[int]:
    vm.succeed("systemctl stop record-memory-use.service")
    assert "Out of memory" not in vm.succeed("journalctl --dmesg --quiet"), (
        f"Linux stopped a process because {vm.name} had no free memory."
    )
    return [int(line) for line in vm.succeed(f"cat {MEMORY_USE_FILE}").splitlines()]


def curl_args_for_request(method: str, body: Any, headers: dict[str, str]) -> list[str]:
    command = ["curl", "--fail", "--silent", "--show-error", "--cookie", "cookies", "--cookie-jar", "cookies"]
    command += ["--request", method, "--header", "Accept: application/json"]
    for name, value in headers.items():
        command += ["--header", f"{name}: {value}"]
    if body is not None:
        command += ["--header", "Content-Type: application/json", "--data", json.dumps(body)]
    return command


def call_api_from_vm(url: str, method: str = "GET", body: Any = None, headers: dict[str, str] | None = None) -> Any:
    command = curl_args_for_request(method, body, headers or {})
    # QEMU can drop parts of long command output, so a shared folder transfers the reply.
    client.succeed(f"{shlex.join([*command, url])} > /tmp/shared/{API_REPLY_FILE}")
    reply = (client.shared_dir / API_REPLY_FILE).read_text()
    return json.loads(reply) if reply.strip() else None


def create_client_git_repository(repository_name: str, flake_directory: str, system: str, selected_input: str) -> None:
    inputs = {
        "input": f"{selected_input}-{repository_name}",
        "shared_input": selected_input,
        "commit_only_value": selected_input,
    }
    selected = shlex.quote(json.dumps({**inputs, "system": system, "repository_name": repository_name}))
    repository = f"{REPOSITORIES_DIRECTORY}/{repository_name}"
    git = f"git -C {repository} -c user.name=client -c user.email=client@localhost"
    client.succeed(
        f"cp -rT --no-preserve=mode {flake_directory} {repository}",
        f"echo {selected} > {repository}/benchmark.json",
        f"{git} init --quiet --initial-branch=main && {git} config maintenance.auto false && {git} add --all",
        "GIT_AUTHOR_DATE=2000-01-01T00:00:00Z GIT_COMMITTER_DATE=2000-01-01T00:00:00Z "
        f"{git} commit --quiet --message=flake",
        f"chown -R git:git {repository}",
    )


def get_min_ping_ms(vm: Any, host: str) -> float:
    return float(vm.succeed(f"ping -q -c 20 -i 0.05 {host}").split(" = ")[1].split("/")[0])


@contextmanager
def slow_vm_network(
    vm: Any, milliseconds: int, gbit_per_second: float | None = None, destination_host: str | None = None
) -> Generator[None]:
    bandwidth_limit = f" rate {gbit_per_second}gbit" if gbit_per_second else ""
    delay = f"netem delay {milliseconds}ms limit 1000000{bandwidth_limit}"
    if destination_host:
        address = vm.succeed(f"getent hosts {destination_host}").split()[0]
        vm.succeed(
            "tc qdisc add dev eth1 root handle 1: prio bands 4",
            f"tc qdisc add dev eth1 parent 1:4 {delay}",
            f"tc filter add dev eth1 parent 1: protocol ip flower dst_ip {address} classid 1:4",
        )
    else:
        vm.succeed(f"tc qdisc add dev eth1 root {delay}")
    ping_ms = get_min_ping_ms(vm, destination_host or "server")
    assert milliseconds <= ping_ms < milliseconds + 2, f"The network delay is {ping_ms} ms instead of {milliseconds} ms."
    yield
    dropped_packets = sum(queue["drops"] for queue in json.loads(vm.succeed("tc -statistics -json qdisc show dev eth1")))
    assert dropped_packets == 0, f"The simulated network lost {dropped_packets} packets."
    vm.succeed("tc qdisc delete dev eth1 root")


@contextmanager
def limit_vm_bandwidth(vm: Any, gbit_per_second: float) -> Generator[None]:
    vm.succeed(f"tc qdisc add dev eth1 root tbf rate {gbit_per_second}gbit burst 1mb limit 4mb")
    yield
    vm.succeed("tc qdisc delete dev eth1 root")


def commit_new_input(repository_name: str, changed_keys: list[str]) -> None:
    repository = f"{REPOSITORIES_DIRECTORY}/{repository_name}"
    selected = json.loads(client.succeed(f"cat {repository}/benchmark.json"))
    selected |= {key: f"{selected[key]}-changed" for key in changed_keys}
    client.succeed(
        f"echo {shlex.quote(json.dumps(selected))} > {repository}/benchmark.json",
        f"git -C {repository} -c user.name=client -c user.email=client@localhost"
        " commit --quiet --all --message=changed",
        f"chown -R git:git {repository}",
        "sync",
    )


def get_qemu_thread_ids(machine: Any) -> list[int]:
    virtual_cpus = machine.qmp_client.send("query-cpus-fast")["return"]
    return [int(task.name) for task in Path(f"/proc/{virtual_cpus[0]['thread-id']}/task").iterdir()]


def get_threads_outside_cpu_threads(machine: Any, cpu_threads: list[int]) -> dict[int, set[int]]:
    unassigned_cpu_threads = {}
    for thread in get_qemu_thread_ids(machine):
        with suppress(ProcessLookupError):
            if unassigned := os.sched_getaffinity(thread) - set(cpu_threads):
                unassigned_cpu_threads[thread] = unassigned
    return unassigned_cpu_threads


def restrict_vm_to_cpu_threads(machine: Any, cpu_threads: list[int]) -> None:
    # Threads started during a pass can still have the old CPU threads, so this repeats until none remain.
    while threads := get_threads_outside_cpu_threads(machine, cpu_threads):
        for thread in threads:
            with suppress(ProcessLookupError):
                os.sched_setaffinity(thread, cpu_threads)


def restart_vm_on_same_cpu_threads(machine: Any) -> None:
    cpu_threads = sorted(os.sched_getaffinity(get_qemu_thread_ids(machine)[0]))
    machine.succeed("sync")
    machine.shutdown()
    machine.start()
    restrict_vm_to_cpu_threads(machine, cpu_threads)
    machine.wait_for_unit("multi-user.target", timeout=dt.timedelta(minutes=5))


def check_thread_cpu_affinity(cpu_threads: dict[str, list[int]]) -> None:
    for machine in machines_qemu:
        if machine.booted and machine.name in cpu_threads:
            threads = get_threads_outside_cpu_threads(machine, cpu_threads[machine.name])
            assert not threads, f"{machine.name} has threads that can use unassigned CPU threads: {threads}"


def start_virtual_machines(
    request: dict[str, Any], result: dict[str, Any], flake_directory: str | None, system: str
) -> None:
    start_all()
    for machine in machines_qemu:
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


def print_last_vm_logs() -> None:
    signal.alarm(120)
    with suppress(Exception):
        for machine in filter(lambda machine: machine.booted, machines_qemu):
            machine.log(machine.execute("journalctl --boot --no-pager --lines=200")[1])
    signal.alarm(0)


def stop_vms_without_waiting() -> None:
    # A command that the time limit interrupted still runs in its virtual machine. The test driver runs sync in every
    # running machine at the end and would wait for that command, at most until the agent stops the measurement.
    for machine in machines_qemu:
        with suppress(Exception):
            machine.crash()


def console_text_since_failed_step() -> str:
    # Error messages of commands reach the console slightly later than their exit status.
    time.sleep(1)
    text = ""
    for vm in machines_qemu:
        # Progress displays clear the line instead of starting a new one.
        lines = "\n".join(vm.full_console_log[-10:]).replace("\x1b[K", "\n").splitlines()
        if last_lines := [line for line in lines if line.strip()][-10:]:
            text += f"\nConsole of {vm.name}:\n" + "\n".join(clean_result_text(line)[-300:] for line in last_lines)
    return text


def run_vm_measurements(
    steps: dict[str, Callable[[str], None]],
    flake_directory: str | None,
    system: str,
    timeout_seconds: int,
    test_mode_flake_directory: str | None,
    test_mode_timeout_seconds: int,
) -> None:
    request = json.loads(Path(os.environ["NIX_PERF_REQUEST"]).read_text())
    if TEST_MODE:
        flake_directory, timeout_seconds = test_mode_flake_directory, test_mode_timeout_seconds
        print(
            f"TEST MODE: time limit {timeout_seconds} seconds, flake {flake_directory}. These are not benchmark results.",
            flush=True,
        )
    result: dict[str, Any] = {
        "metrics": saved_metrics,
        "feature_errors": saved_feature_errors,
        "feature_partial_reasons": saved_feature_partial_reasons,
        "failure": None,
        "machines": {},
    }

    def stop_at_time_limit(*_: object) -> None:
        raise TimeoutError(f"reached the time limit of {timeout_seconds} seconds")

    signal.signal(signal.SIGALRM, stop_at_time_limit)
    try:
        start_virtual_machines(request, result, flake_directory, system)
    except Exception:
        print_last_vm_logs()
        raise
    if request["open_shell"]:
        readline.parse_and_bind("tab: complete")
        code.interact("The machines are ready. All functions of the tool and the test are available.", local=globals())
        return
    steps["check_cpu_cores"] = lambda _: check_thread_cpu_affinity(request["cpu_threads"])
    for name, step in steps.items():
        for vm in machines_qemu:
            vm.full_console_log.clear()
        signal.alarm(timeout_seconds)
        step_start = time.monotonic()
        try:
            step(request["input"])
        except Exception as error:
            result["failure"] = clean_result_text(f"{name}: {type(error).__name__}: {error}")[:4000]
            break
        finally:
            signal.alarm(0)
            # The logs show how close every function comes to its time limit.
            print(f"Function {name}: {time.monotonic() - step_start:.0f} of {timeout_seconds} seconds", flush=True)
    if result["failure"] is not None:
        result["failure"] += console_text_since_failed_step()

    Path(request["directory"], "result.json").write_text(json.dumps(result))
    if result["failure"] is not None:
        print_last_vm_logs()
        stop_vms_without_waiting()
