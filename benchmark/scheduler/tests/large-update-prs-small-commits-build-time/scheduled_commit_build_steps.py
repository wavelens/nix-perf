# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics
from contextlib import ExitStack

COMMIT_SCHEDULE_FILE = f"{REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/commit_push_time_and_best_seconds.json"
VM_GBIT_PER_SECOND = 1


def read_sent_network_bytes(vms: list[Any]) -> int:
    # Every packet between two machines leaves one of them through this interface, so each byte counts once.
    return sum(int(vm.succeed("cat /sys/class/net/eth1/statistics/tx_bytes")) for vm in vms)


def log_build_summary(attempts: list[BuildAttempt], start: float, seconds: float) -> None:
    for builder in running_vms_for_machine_name("builder"):
        slots = int(builder.succeed("nproc"))
        built = [attempt for attempt in attempts if attempt.builder == builder.name]
        used_seconds = sum((attempt.end or start + seconds) - attempt.start for attempt in built)
        print(f"{builder.name}: {len(built)} builds, {used_seconds / (slots * seconds):.0%} of the build slots in use")
    package_count = len({attempt.package for attempt in attempts})
    print(f"{len(attempts)} builds for {package_count} packages, {seconds:.0f} seconds in total")


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    set_vm_clocks_to_host(running_vms_for_machine_name("builder"))
    sync_and_wait_for_vms_idle([server])


def measure(selected_input: str) -> None:
    schedule = json.loads(client.succeed(f"cat {COMMIT_SCHEDULE_FILE}"))
    push_delays: dict[str, float] = schedule["commitPushDelaysByRepo"]
    push_times: dict[str, float] = {}
    with ExitStack() as bandwidth_limits:
        vms = [server, client, *running_vms_for_machine_name("builder")]
        for vm in vms:
            bandwidth_limits.enter_context(limit_vm_bandwidth(vm, VM_GBIT_PER_SECOND))
        sent_bytes_before = read_sent_network_bytes(vms)
        start = time.time()
        for name, delay in sorted(push_delays.items(), key=lambda item: item[1]):
            time.sleep(max(0, start + delay - time.time()))
            push_times[name] = time.time()
            start_flake_build(name)
        wait_until_commits_succeed(list(push_delays))
        seconds = time.time() - start
        sent_bytes = read_sent_network_bytes(vms) - sent_bytes_before

    attempts = read_build_attempts()
    log_build_summary(attempts, start, seconds)
    print(f"Seconds between the planned and the real push: { {name: round(push_times[name] - start - push_delays[name], 1) for name in push_delays} }")

    small_commit_seconds = []
    for name in push_delays:
        if name.startswith("small-commit-"):
            ends = [attempt.end for attempt in attempts if attempt.package == name and attempt.end is not None]
            small_commit_seconds.append(min(ends) - push_times[name])
    print(f"Seconds until each small commit was built: {small_commit_seconds}")
    save_metric_value("commit_build_span_over_best_time", seconds / schedule["shortestBuildSeconds"])
    save_metric_value("commit_to_package_build_seconds_full_queue", statistics.median(small_commit_seconds))
    save_metric_value("network_gibibytes_sent", sent_bytes / 2**30)
    save_metric_value("builds_per_package", len(attempts) / len({attempt.package for attempt in attempts}))


def check(selected_input: str) -> None:
    pass
