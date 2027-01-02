# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

DEPENDENCY_TIMEOUT_SECONDS = 1200
ROUND_COUNT = measured_rounds(5)
DEPENDENCIES = [name for name in REPOSITORY_NAMES if "-commit" not in name]


def read_commit_build_attempts(commits: list[str]) -> list[BuildAttempt]:
    return [attempt for attempt in read_build_attempts() if attempt.package in commits]


def build_dependency_and_time_commits(dependency: str) -> float:
    commits = [name for name in REPOSITORY_NAMES if name.startswith(f"{dependency}-commit")]
    for name in [dependency, *commits]:
        commit_new_input(name, ["shared_input"])
    evaluate_and_build_flake(dependency, DEPENDENCY_TIMEOUT_SECONDS)
    sync_and_wait_for_vms_idle(machines_qemu)
    known_attempts = read_commit_build_attempts(commits)
    start = time.monotonic()
    for name in commits:
        start_flake_build(name)
    wait_until_commits_succeed(commits)
    seconds = time.monotonic() - start

    attempts = [attempt for attempt in read_commit_build_attempts(commits) if attempt not in known_attempts]
    assert len(attempts) == len(commits), f"The builders built a package twice: {attempts}"
    first_start = min(attempt.start for attempt in attempts)
    starts = [(attempt.package, attempt.builder, attempt.start - first_start) for attempt in attempts]
    print(f"{seconds} seconds with {dependency}, seconds after the first start: {starts}")
    return seconds


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    for dependency in DEPENDENCIES:
        build_dependency_and_time_commits(dependency)


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {dependency: [] for dependency in DEPENDENCIES}
    for round_number in range(ROUND_COUNT):
        for dependency in DEPENDENCIES if round_number % 2 == 0 else reversed(DEPENDENCIES):
            seconds[dependency].append(build_dependency_and_time_commits(dependency))
    print(f"Seconds until all commits were built: {seconds}")
    for dependency, values in seconds.items():
        metric = f"eight_packages_{dependency.replace('-', '_')}_seconds"
        save_metric_value(metric, statistics.median(values))


def check(selected_input: str) -> None:
    pass
