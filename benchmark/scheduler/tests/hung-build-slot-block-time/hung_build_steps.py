# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics


def package_start_times(repository_name: str) -> list[float]:
    return [attempt.start for attempt in read_build_attempts() if attempt.package.startswith(f"{repository_name}-")]


def assert_no_hung_build_process(limit_seconds: int) -> None:
    [builder] = running_vms_for_machine_name("builder")
    builder.wait_until_fails("pgrep --full '[s]leep infinity'", timeout=3 * limit_seconds + 60)


def slot_blocked_seconds(round_name: str, limit_seconds: int) -> float:
    hung_commit, waiting_commit = f"{round_name}-hung", f"{round_name}-waiting"
    slot_count = count_builder_slots()
    sync_and_wait_for_vms_idle(machines_qemu)
    start_flake_build(hung_commit)
    wait_for_condition(lambda: len(package_start_times(hung_commit)) == slot_count, timeout_seconds=limit_seconds)
    start_flake_build(waiting_commit)
    wait_until_commits_are_queued([hung_commit, waiting_commit])
    [builder] = running_vms_for_machine_name("builder")
    hung_seconds = float(builder.succeed("echo $EPOCHREALTIME")) - min(package_start_times(hung_commit))
    assert hung_seconds < limit_seconds, f"The second commit was in the queue only after {hung_seconds} seconds."
    assert not package_start_times(waiting_commit), "A package started although all build slots were in use."

    wait_until_commits_succeed([waiting_commit])
    try:
        wait_until_commits_succeed([hung_commit])
    except (AssertionError, ToolFailure) as failure:
        print(f"The commit with the hung builds failed: {failure}")
    else:
        raise AssertionError("The scheduler reported success for a commit with hung builds.")
    assert_no_hung_build_process(limit_seconds)

    hung_starts, waiting_starts = package_start_times(hung_commit), package_start_times(waiting_commit)
    seconds = min(waiting_starts) - min(hung_starts)
    print(f"{round_name}: {seconds} seconds until the next package started, {len(hung_starts)} hung builds")
    assert seconds > limit_seconds - 1, f"A build slot was free after {seconds} seconds, before the time limit."
    return seconds


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()


def measure(selected_input: str) -> None:
    results: dict[str, list[float]] = {case: [] for case in LIMIT_SECONDS_BY_CASE}
    for round_number in range(1, ROUND_COUNT + 1):
        for case, limit_seconds in LIMIT_SECONDS_BY_CASE.items():
            results[case].append(slot_blocked_seconds(f"{case}{round_number}", limit_seconds))
    print(f"Seconds until the next package started: {results}")
    limit_worked = min(results["silent"]) < LIMIT_SECONDS_BY_CASE["printing"]
    assert limit_worked, "The limit for builds without output didn't stop the silent builds."
    for case, seconds in results.items():
        save_metric_value(f"build_slot_blocked_by_{case}_build_seconds", statistics.median(seconds))
    hung_start_count = sum("-hung-" in attempt.package for attempt in read_build_attempts())
    save_metric_value("hung_build_starts_per_commit", hung_start_count / (ROUND_COUNT * len(results)))


def check(selected_input: str) -> None:
    pass
