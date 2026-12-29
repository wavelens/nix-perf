# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics


def measure_chain_and_independent_build(filler_name: str, measured_name: str) -> tuple[float, int]:
    sync_and_wait_for_vms_idle([server])
    start_flake_build(filler_name)
    wait_for_condition(lambda: count_running_builds() == count_builder_slots(), timeout_seconds=300)
    start_flake_build(measured_name)
    wait_until_commits_are_queued([filler_name, measured_name])
    assert all(attempt.end is None for attempt in read_build_attempts() if attempt.package.startswith(filler_name)), (
        f"The first packages finished before the scheduler knew all packages of {measured_name}."
    )

    wait_until_commits_succeed([filler_name, measured_name])
    packages = read_package_paths(measured_name)
    attempts = [attempt for attempt in read_build_attempts() if attempt.package in packages]
    attempts.sort(key=lambda attempt: attempt.start)
    build_order = [attempt.package for attempt in attempts]
    assert sorted(build_order) == sorted(packages), f"The builder didn't build every package exactly once: {build_order}"

    ends = [attempt.end for attempt in attempts if attempt.end is not None]
    assert len(ends) == len(packages), f"{len(packages) - len(ends)} builds have no recorded end."
    first_start = attempts[0].start
    chain_starts = [round(attempt.start - first_start, 1) for attempt in attempts if "-chain-" in attempt.package]
    print(f"Seconds until each package of the chain of {measured_name} started: {chain_starts}")
    rank = next(rank for rank, package in enumerate(build_order, start=1) if "-chain-" in package)
    return max(ends) - first_start, rank


def measure(selected_input: str) -> None:
    results = []
    for filler_name, measured_name in repository_names_by_round():
        results.append(measure_chain_and_independent_build(filler_name, measured_name))
        print(f"Seconds until all packages were built and rank of the first package of the chain: {results[-1]}")
    seconds, ranks = zip(*results, strict=True)
    save_metric_value("seconds_until_all_packages_built_with_chain_contention", statistics.mean(seconds))
    save_metric_value("long_chain_first_package_rank", statistics.mean(ranks))


def check(selected_input: str) -> None:
    pass
