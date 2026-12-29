# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

MEASURED_ROUNDS = 3


def start_commit_and_measure_build_times(repository_name: str) -> tuple[float, float]:
    jobs = f"{REPOSITORIES_DIRECTORY}/{repository_name}#hydraJobs"
    packages = json.loads(client.succeed(f"nix eval --json {jobs} --apply builtins.attrNames"))
    sync_and_wait_for_vms_idle([server])
    commit_start = float(builder.succeed("date +%s.%N"))
    start_flake_build(repository_name)
    wait_until_commits_succeed([repository_name])

    attempts = [attempt for attempt in read_build_attempts() if attempt.start > commit_start]
    built_packages = sorted(attempt.package for attempt in attempts)
    assert built_packages == sorted(packages), f"The builder didn't build every package exactly once: {built_packages}"
    ends = [attempt.end for attempt in attempts if attempt.end is not None]
    assert len(ends) == len(packages), f"{len(packages) - len(ends)} builds have no recorded end."

    starts = sorted(round(attempt.start - commit_start, 1) for attempt in attempts)
    print(f"Seconds until each build of {repository_name} started: {starts}")
    return min(attempt.start for attempt in attempts) - commit_start, max(ends) - commit_start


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
            results[name].append(start_commit_and_measure_build_times(name))
    first_start, last_end = (statistics.median(times) for times in zip(*results["many-packages"], strict=True))
    save_metric_value("commit_to_first_build_seconds_many_packages", first_start)
    save_metric_value("many_packages_commit_build_seconds", last_end)
    save_metric_value(
        "commit_to_first_build_seconds_one_package",
        statistics.median(start for start, _ in results["one-package"]),
    )


def check(selected_input: str) -> None:
    pass
