# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 3
DELAYS_MS = (0, 100)
BUILD_TIMEOUT_SECONDS = 1800


def measure_commit_seconds(repository_name: str) -> float:
    commit_new_input(repository_name, ["input"])
    sync_and_wait_for_vms_idle(machines_qemu)
    start = time.monotonic()
    evaluate_and_build_flake(repository_name, BUILD_TIMEOUT_SECONDS)
    return time.monotonic() - start


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    for name in REPOSITORY_NAMES:
        evaluate_and_build_flake(name, BUILD_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    seconds: dict[tuple[str, int], list[float]] = {(name, delay): [] for name in REPOSITORY_NAMES for delay in DELAYS_MS}
    for round_number in range(ROUND_COUNT):
        for delay in DELAYS_MS if round_number % 2 else reversed(DELAYS_MS):
            with slow_vm_network(builder, delay, destination_host="server"):
                cache_ping_ms = get_min_ping_ms(builder, "client")
                assert cache_ping_ms < 2, f"The connection to the binary cache has a delay of {cache_ping_ms} ms."
                for name in REPOSITORY_NAMES:
                    seconds[name, delay].append(measure_commit_seconds(name))
    print(f"Seconds per commit: {seconds}")
    for (name, delay), rounds in seconds.items():
        save_metric_value(f"{name}_packages_{delay}ms_delay_seconds", statistics.median(rounds))


def check(selected_input: str) -> None:
    pass
