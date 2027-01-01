# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

QUEUE_TIMEOUT_SECONDS = 2400
MEMORY_RECORDING_SECONDS = 10
SECONDS_WITHOUT_CACHE_REQUESTS = 5


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()


def wait_until_cache_requests_end() -> None:
    def count_cache_requests() -> int:
        return int(client.succeed("wc --lines < /var/log/nginx/access.log"))

    def has_no_new_requests() -> bool:
        request_count = count_cache_requests()
        time.sleep(SECONDS_WITHOUT_CACHE_REQUESTS)
        return count_cache_requests() == request_count

    wait_for_condition(has_no_new_requests, QUEUE_TIMEOUT_SECONDS)


def measure_server_memory_mib() -> float:
    sync_and_wait_for_vms_idle([server])
    start_memory_log_and_return_initial_use(server)
    time.sleep(MEMORY_RECORDING_SECONDS)
    return statistics.median(stop_memory_recording(server)) / 1024


def measure(selected_input: str) -> None:
    started_commits: list[str] = []
    for name, package_count in WAITING_PACKAGES_BY_REPO.items():
        start = time.monotonic()
        start_flake_build(name)
        started_commits.append(name)
        wait_until_commits_are_queued(started_commits)
        wait_for_condition(lambda: len(read_build_attempts()) == len(started_commits), QUEUE_TIMEOUT_SECONDS)
        wait_until_cache_requests_end()
        print(f"{package_count} packages wait after {time.monotonic() - start} seconds.")
        save_metric_value(f"server_memory_mib_with_{package_count}_waiting_packages", measure_server_memory_mib())


def check(selected_input: str) -> None:
    attempts = read_build_attempts()
    assert len(attempts) == len(REPOSITORY_NAMES), f"Unexpected builds: {attempts}"
    assert all(attempt.end is None for attempt in attempts), f"A build ended before the end of the test: {attempts}"
    count_in_store = "ls /nix/store | grep --count 'dependent-package-.*[.]drv$'"
    evaluated_packages = int(server.succeed(evaluated_package_count_command("dependent-package-") or count_in_store))
    expected_packages = sum(WAITING_PACKAGES_BY_REPO.values())
    assert evaluated_packages == expected_packages, f"{evaluated_packages} of {expected_packages} packages were evaluated."
