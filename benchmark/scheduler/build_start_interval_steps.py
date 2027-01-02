# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

BUILD_TIMEOUT_SECONDS = 3600
ROUND_COUNT = measured_rounds(7)


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    evaluate_and_build_flake("flake1", BUILD_TIMEOUT_SECONDS)


def measure_milliseconds_between_build_starts(
    compared_value_per_chain: list[int], builds_per_chain: int
) -> dict[int, float]:
    [package_machine] = running_vms_for_machine_name(PACKAGE_STORE_MACHINE_KIND)
    milliseconds: dict[int, list[float]] = {value: [] for value in compared_value_per_chain}
    for _ in range(ROUND_COUNT):
        commit_new_input("flake1", ["input"])
        package = client.succeed(f"nix eval --raw {REPOSITORIES_DIRECTORY}/flake1#hydraJobs.job.outPath")
        sync_and_wait_for_vms_idle(machines_qemu)
        evaluate_and_build_flake("flake1", BUILD_TIMEOUT_SECONDS)
        start_times = [float(line) for line in package_machine.succeed(f"cat {package}").split()]
        assert len(start_times) == builds_per_chain * len(compared_value_per_chain), "Some start times are missing."
        seconds = dict.fromkeys(compared_value_per_chain, 0.0)
        for position, value in enumerate(compared_value_per_chain):
            chain_start_times = start_times[position * builds_per_chain : (position + 1) * builds_per_chain]
            seconds[value] += chain_start_times[-1] - chain_start_times[0]
        for value, total in seconds.items():
            interval_count = compared_value_per_chain.count(value) * (builds_per_chain - 1)
            milliseconds[value].append(total * 1000 / interval_count)
    print(f"Milliseconds between two starts: {milliseconds}")
    return {value: statistics.median(rounds) for value, rounds in milliseconds.items()}
