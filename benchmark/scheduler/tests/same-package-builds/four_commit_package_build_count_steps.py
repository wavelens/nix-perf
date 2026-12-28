# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics


def build_shared_packages(repository_names: list[str]) -> tuple[float, float]:
    package_paths = [read_package_paths(name) for name in repository_names]
    shared_packages = dict(set.intersection(*(set(paths.items()) for paths in package_paths)))
    assert len(shared_packages) == len(package_paths[0]) - 1, "The commits don't share all packages except one."
    sync_and_wait_for_vms_idle([server])
    start = time.monotonic()
    for name in repository_names:
        start_flake_build(name)
    wait_until_commits_are_queued(repository_names)
    finished = [attempt.package for attempt in read_build_attempts() if attempt.end is not None]
    assert shared_packages.keys().isdisjoint(finished), "A package finished before the scheduler knew all commits."
    wait_until_commits_succeed(repository_names)
    seconds = time.monotonic() - start

    attempts = [attempt for attempt in read_build_attempts() if attempt.package in shared_packages]
    finished_packages = {attempt.package for attempt in attempts if attempt.end is not None}
    assert finished_packages == shared_packages.keys(), "A shared package has no finished build."
    builds_by_builder = {
        vm.name: sum(attempt.builder == vm.name for attempt in attempts) for vm in running_vms_for_machine_name("builder")
    }
    print(f"Builds of the {len(shared_packages)} shared packages: {builds_by_builder}")
    return len(attempts) / len(shared_packages), seconds


def measure(selected_input: str) -> None:
    results = []
    for repository_names in repository_names_by_round():
        results.append(build_shared_packages(repository_names))
        print(f"Builds per shared package and seconds until all commits were built: {results[-1]}")
    build_counts, seconds = zip(*results, strict=True)
    save_metric_value("shared_package_build_count_for_four_commits", max(build_counts))
    save_metric_value("four_commit_shared_package_build_seconds", statistics.median(seconds))


def check(selected_input: str) -> None:
    pass
