# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

DEPENDENCY_TIMEOUT_SECONDS = 1200
ROUND_COUNT = 5
SIZES = ["large", "small"]


def build_dependency_and_time_commits(size: str) -> float:
    commits = [name for name in REPOSITORY_NAMES if name.startswith(f"{size}-commit")]
    for name in [f"{size}-dependency", *commits]:
        commit_new_input(name, ["shared_input"])
    evaluate_and_build_flake(f"{size}-dependency", DEPENDENCY_TIMEOUT_SECONDS)
    sync_and_wait_for_vms_idle(machines_qemu)
    known_attempts = read_build_attempts()
    start = time.monotonic()
    for name in commits:
        start_flake_build(name)
    wait_until_commits_succeed(commits)
    seconds = time.monotonic() - start

    attempts = [attempt for attempt in read_build_attempts() if attempt not in known_attempts]
    commit_attempts = [attempt for attempt in attempts if attempt.package in commits]
    assert len(commit_attempts) == len(commits), f"The builders built a package twice: {attempts}"
    first_start = min(attempt.start for attempt in attempts)
    starts = [(attempt.package, attempt.builder, attempt.start - first_start) for attempt in attempts]
    print(f"{seconds} seconds with the {size} dependency, seconds after the first build start: {starts}")
    return seconds


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    for size in SIZES:
        build_dependency_and_time_commits(size)


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {size: [] for size in SIZES}
    for round_number in range(ROUND_COUNT):
        for size in SIZES if round_number % 2 == 0 else reversed(SIZES):
            seconds[size].append(build_dependency_and_time_commits(size))
    print(f"Seconds until all commits were built: {seconds}")
    for size in SIZES:
        save_metric_value(f"eight_packages_{size}_dependency_seconds", statistics.median(seconds[size]))


def check(selected_input: str) -> None:
    pass
