# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

MEASURED_ROUNDS = 3


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    builder.require_unit_state("build-process-log.service")
    for name in REPOSITORY_NAMES:
        start_flake_build(name)
        wait_until_commits_succeed([name])


def measure(selected_input: str) -> None:
    build_seconds: dict[str, list[float]] = {name: [] for name in REPOSITORY_NAMES}
    for _ in range(MEASURED_ROUNDS):
        for name in REPOSITORY_NAMES:
            commit_new_input(name, ["input"])
            job_names = read_job_names(name)
            packages = [*job_names, *(f"needed-by-{job}" for job in job_names)]
            _, seconds = start_commit_and_measure_build_times(name, packages)
            build_seconds[name].append(seconds)
    save_metric_value("commit_build_seconds_read_by_evaluation", statistics.median(build_seconds["read-by-evaluation"]))
    save_metric_value("commit_build_seconds_only_dependency", statistics.median(build_seconds["only-dependency"]))


def check(selected_input: str) -> None:
    pass
