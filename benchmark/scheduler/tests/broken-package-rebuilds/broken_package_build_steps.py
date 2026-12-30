# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 3
NEXT_COMMIT_COUNT = 3
COMMIT_TIMEOUT_SECONDS = 300


def count_builds(package: str) -> int:
    return sum(attempt.package == package for attempt in read_build_attempts())


def wait_for_broken_package_builds() -> int:
    wait_for_condition(
        lambda: all(attempt.end for attempt in read_build_attempts() if attempt.package == "broken-library"), 60
    )
    build_seconds = [
        attempt.end - attempt.start
        for attempt in read_build_attempts()
        if attempt.package == "broken-library" and attempt.end
    ]
    assert all(SECONDS_UNTIL_FAILURE - 1 < seconds < SECONDS_UNTIL_FAILURE + 10 for seconds in build_seconds), (
        f"The builds of the broken package took {build_seconds} seconds instead of {SECONDS_UNTIL_FAILURE}."
    )
    return len(build_seconds)


def start_build_and_return_failure_seconds(changed_keys: list[str]) -> float:
    [name] = REPOSITORY_NAMES
    commit_new_input(name, changed_keys)
    sync_and_wait_for_vms_idle(machines_qemu)
    independent_builds = count_builds("independent-package")
    broken_builds = wait_for_broken_package_builds()
    start = time.monotonic()
    try:
        evaluate_and_build_flake(name, COMMIT_TIMEOUT_SECONDS)
    except ToolFailure as failure:
        seconds = time.monotonic() - start
        reason = str(failure)
        print(f"The commit failed after {seconds} seconds: {reason}")
    else:
        raise AssertionError("The scheduler reported success for a commit with a broken package.")
    assert seconds < COMMIT_TIMEOUT_SECONDS, "The scheduler didn't report the failure in time."
    assert count_builds("independent-package") > independent_builds, "The independent package wasn't built."
    if wait_for_broken_package_builds() == broken_builds:
        assert "broken-library" in reason, f"The commit failed without a build of the broken package: {reason}"
    assert count_builds("application") == 0, "A package was built although its dependency is broken."
    return seconds


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()


def measure(selected_input: str) -> None:
    build_counts, first_seconds, next_seconds = [], [], []
    for _ in range(ROUND_COUNT):
        earlier_builds = wait_for_broken_package_builds()
        first_seconds.append(start_build_and_return_failure_seconds(["input", "shared_input"]))
        assert wait_for_broken_package_builds() > earlier_builds, "The new broken package wasn't built."
        next_seconds += [start_build_and_return_failure_seconds(["input"]) for _ in range(NEXT_COMMIT_COUNT)]
        build_counts.append(wait_for_broken_package_builds() - earlier_builds)
    print(f"Builds: {build_counts}, seconds of first commits: {first_seconds}, of next commits: {next_seconds}")
    save_metric_value("unchanged_broken_package_build_count_for_four_commits", statistics.fmean(build_counts))
    save_metric_value("broken_package_first_commit_failure_seconds", statistics.median(first_seconds))
    save_metric_value("broken_package_next_commit_failure_seconds", statistics.median(next_seconds))


def check(selected_input: str) -> None:
    pass
