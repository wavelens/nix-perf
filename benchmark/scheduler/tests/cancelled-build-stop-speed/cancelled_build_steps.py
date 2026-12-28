# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

LONGEST_STOP_SECONDS = 900
SECONDS_WITHOUT_NEW_BUILDS = 30


def have_builds_stopped(builder: Any) -> bool:
    last_change, running = read_running_builds(builder)[-1]
    return running == 0 and float(builder.succeed("echo $EPOCHREALTIME")) - last_change > SECONDS_WITHOUT_NEW_BUILDS


def cancel_and_return_stop_and_build_seconds(repository_names: list[str]) -> tuple[float, float]:
    builders = running_vms_for_machine_name("builder")
    cancel = get_cancel_function(repository_names)
    cancel_times = [float(builder.succeed("echo $EPOCHREALTIME")) for builder in builders]
    cancel()
    wait_for_condition(lambda: all(map(have_builds_stopped, builders)), LONGEST_STOP_SECONDS)
    stop_seconds, build_seconds = [], []
    for builder, cancel_time in zip(builders, cancel_times, strict=True):
        timeline = [(round(change - cancel_time, 2), running) for change, running in read_running_builds(builder)]
        after_cancel = [entry for entry in timeline if entry[0] > 0]
        print(f"{builder.name}: seconds after the cancellation and running builds: {after_cancel}")
        stop_seconds.append(timeline[-1][0])
        build_seconds.append(sum_running_build_seconds(builder, cancel_time))
    return max(stop_seconds), sum(build_seconds)


def measure(selected_input: str) -> None:
    slot_count = count_builder_slots()
    results: list[tuple[float, float]] = []
    for repository_names in repository_names_by_round():
        for name in repository_names:
            start_flake_build(name)
        wait_until_commits_are_queued(repository_names)
        wait_for_condition(lambda: count_running_builds() == slot_count, timeout_seconds=300)
        results.append(cancel_and_return_stop_and_build_seconds(repository_names))
        print(f"Seconds until the builds of {repository_names} stopped and sum of their build seconds: {results[-1]}")
    stop_seconds, build_seconds = zip(*results, strict=True)
    save_metric_value("seconds_until_cancelled_builds_stopped", statistics.median(stop_seconds))
    save_metric_value("seconds_on_cancelled_builds_after_cancel", statistics.mean(build_seconds))


def check(selected_input: str) -> None:
    pass
