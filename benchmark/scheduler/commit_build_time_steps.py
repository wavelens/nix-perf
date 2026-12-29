# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def start_commit_and_measure_build_times(repository_name: str, expected_packages: list[str]) -> tuple[float, float]:
    sync_and_wait_for_vms_idle([server])
    commit_start = float(builder.succeed("date +%s.%N"))
    start_flake_build(repository_name)
    wait_until_commits_succeed([repository_name])

    attempts = [attempt for attempt in read_build_attempts() if attempt.start > commit_start]
    built_packages = sorted(attempt.package for attempt in attempts)
    assert built_packages == sorted(expected_packages), f"Not every package was built exactly once: {built_packages}"
    ends = [attempt.end for attempt in attempts if attempt.end is not None]
    assert len(ends) == len(expected_packages), f"{len(expected_packages) - len(ends)} builds have no recorded end."

    starts = sorted(round(attempt.start - commit_start, 1) for attempt in attempts)
    print(f"Seconds until each build of {repository_name} started: {starts}")
    return min(attempt.start for attempt in attempts) - commit_start, max(ends) - commit_start


def read_job_names(repository_name: str) -> list[str]:
    jobs = f"{REPOSITORIES_DIRECTORY}/{repository_name}#hydraJobs"
    names: list[str] = json.loads(client.succeed(f"nix eval --json {jobs} --apply builtins.attrNames"))
    return names
