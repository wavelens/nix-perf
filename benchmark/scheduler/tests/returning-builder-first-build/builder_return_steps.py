# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

MEASURED_ROUNDS = 3


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()


def count_running_builds_on_builder1() -> int:
    return sum(attempt.builder == "builder1" and attempt.end is None for attempt in read_build_attempts())


def read_network_ready_time(machine: Any) -> float:
    now, uptime, network_ready_microseconds = machine.succeed(
        "date +%s.%N; cut --delimiter=' ' --fields=1 /proc/uptime;"
        " systemctl show network.target --property=ActiveEnterTimestampMonotonic --value"
    ).split()
    return float(now) - float(uptime) + int(network_ready_microseconds) / 1_000_000


def measure_seconds_until_returned_builder_builds() -> float:
    cpu_threads = shut_down_vm_and_get_cpu_threads(builder2)
    for name in REPOSITORY_NAMES:
        start_flake_build(name)
    slots = int(builder1.succeed("nproc"))
    wait_for_condition(lambda: count_running_builds_on_builder1() == slots, timeout_seconds=300)
    start_vm_on_cpu_threads(builder2, cpu_threads)
    network_ready_time = read_network_ready_time(builder2)
    wait_until_commits_succeed(REPOSITORY_NAMES)
    build_starts = [attempt.start for attempt in read_build_attempts() if attempt.builder == "builder2"]
    if not build_starts:
        raise ToolFailure("The returned builder got no build before all packages were built.")
    print(f"builder2 built {len(build_starts)} packages.")
    return min(build_starts) - network_ready_time


def measure(selected_input: str) -> None:
    results = []
    for number in range(MEASURED_ROUNDS):
        if number > 0:
            for name in REPOSITORY_NAMES:
                commit_new_input(name, ["input"])
        sync_and_wait_for_vms_idle([server])
        results.append(measure_seconds_until_returned_builder_builds())
        print(f"The first build started {results[-1]:.1f} seconds after the network of builder2 was ready.")
    save_metric_value("builder_network_ready_to_first_build_seconds", statistics.mean(results))


def check(selected_input: str) -> None:
    for name in REPOSITORY_NAMES:
        for store_path in read_package_paths(name).values():
            verify_delivered_package(store_path)
