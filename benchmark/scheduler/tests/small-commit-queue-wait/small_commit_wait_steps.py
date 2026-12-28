# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

BUILD_ATTEMPT_LOG = "/build-attempts/log"
SMALL_COMMIT_COUNT = 10
SMALL_COMMIT_TIMEOUT_SECONDS = 3600
LARGE_COMMITS_TIMEOUT_SECONDS = 3600
LARGE_REPOSITORIES = [name for name in REPOSITORY_NAMES if name.startswith("large-")]


def count_large_packages(event: str) -> int:
    logs = [builder.succeed(f"cat {BUILD_ATTEMPT_LOG}") for builder in running_vms_for_machine_name("builder")]
    lines = [line.split() for log in logs for line in log.splitlines()]
    return sum(package.startswith("large-") and logged_event == event for package, logged_event, *_ in lines)


def count_running_large_packages() -> int:
    finished = count_large_packages("success")
    return count_large_packages("start") - finished


def count_large_packages_in_flake() -> int:
    settings = json.loads(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/package_settings.json"))
    return sum(len(settings["packagesByRepo"][name]) for name in LARGE_REPOSITORIES)


def count_builder_slots() -> int:
    return sum(int(builder.succeed("nproc")) for builder in running_vms_for_machine_name("builder"))


def build_new_small_commit() -> float:
    commit_new_input("small", ["input"])
    start = time.monotonic()
    evaluate_and_build_flake("small", SMALL_COMMIT_TIMEOUT_SECONDS)
    return time.monotonic() - start


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    evaluate_and_build_flake("small", SMALL_COMMIT_TIMEOUT_SECONDS)
    sync_and_wait_for_vms_idle([server])


def measure(selected_input: str) -> None:
    seconds_without_queue = [build_new_small_commit() for _ in range(SMALL_COMMIT_COUNT)]
    print(f"Small commits without a queue: {seconds_without_queue} seconds")

    for name in LARGE_REPOSITORIES:
        start_flake_build(name)
    package_count = count_large_packages_in_flake()
    slot_count = count_builder_slots()
    wait_for_condition(lambda: count_large_packages("success") >= package_count / 10, timeout_seconds=900)

    seconds_with_queue: list[float] = []
    while len(seconds_with_queue) < SMALL_COMMIT_COUNT:
        if seconds_with_queue and count_large_packages("start") > package_count / 2:
            break
        with suppress(TimeoutError):
            wait_for_condition(lambda: count_running_large_packages() >= slot_count, timeout_seconds=10)
        started, busy_slots = count_large_packages("start"), count_running_large_packages()
        seconds_with_queue.append(build_new_small_commit())
        started_meanwhile = count_large_packages("start") - started
        print(
            f"Small commit: {seconds_with_queue[-1]} seconds, {busy_slots} of {slot_count} build slots in use before,"
            f" {started_meanwhile} large packages started meanwhile"
        )

    save_metric_value("small_commit_seconds_with_full_queue", statistics.median(seconds_with_queue))
    save_metric_value("small_commit_seconds_without_queue", statistics.median(seconds_without_queue))


def check(selected_input: str) -> None:
    package_count = count_large_packages_in_flake()
    wait_for_condition(lambda: count_large_packages("success") >= package_count, LARGE_COMMITS_TIMEOUT_SECONDS)
    started = count_large_packages("start")
    assert started == package_count, f"The builders started {started} builds for {package_count} large packages."
