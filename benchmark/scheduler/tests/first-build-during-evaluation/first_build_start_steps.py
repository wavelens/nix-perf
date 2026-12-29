# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

MEASURED_ROUNDS = 3


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    builder.require_unit_state("build-process-log.service")
    start_flake_build("one-package")
    wait_until_commits_succeed(["one-package"])


def measure(selected_input: str) -> None:
    results: dict[str, list[tuple[float, float]]] = {name: [] for name in REPOSITORY_NAMES}
    for _ in range(MEASURED_ROUNDS):
        for name in REPOSITORY_NAMES:
            commit_new_input(name, ["input"])
            results[name].append(start_commit_and_measure_build_times(name, read_job_names(name)))
    first_start, last_end = (statistics.median(times) for times in zip(*results["many-packages"], strict=True))
    save_metric_value("commit_to_first_build_seconds_many_packages", first_start)
    save_metric_value("many_packages_commit_build_seconds", last_end)
    save_metric_value(
        "commit_to_first_build_seconds_one_package",
        statistics.median(start for start, _ in results["one-package"]),
    )


def check(selected_input: str) -> None:
    pass
