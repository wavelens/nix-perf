# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

SECONDS_BEFORE_SHUTDOWN = 20
SECONDS_WITHOUT_SERVER = 60
LONGEST_BUILD_SECONDS = 3600


def read_package_seconds(repository_names: list[str]) -> list[int]:
    settings = json.loads(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/package_settings.json"))
    return [package["seconds"] for name in repository_names for package in settings["packagesByRepo"][name]]


def read_package_paths(repository_name: str) -> list[str]:
    jobs = f"{REPOSITORIES_DIRECTORY}/{repository_name}#hydraJobs"
    paths = client.succeed(f"nix eval --json {jobs} --apply 'builtins.mapAttrs (_: job: job.outPath)'")
    return list(json.loads(paths).values())


def sum_builder_seconds_in_use() -> float:
    return sum(map(sum_running_build_seconds, running_vms_for_machine_name("builder")))


def wait_for_listed_packages(store_paths: list[str]) -> None:
    remaining = list(store_paths)

    def are_all_listed() -> bool:
        with suppress(AssertionError):
            while remaining:
                check_package_listed(remaining[0])
                remaining.pop(0)
        return not remaining

    wait_for_condition(are_all_listed, LONGEST_BUILD_SECONDS)


def wait_for_busy_builders_with_stable_builds() -> None:
    needed_builds = MIN_ACTIVE_BUILD_SLOT_SHARE * count_builder_slots()
    last_count = 0
    last_change = time.monotonic()

    def is_build_count_stable() -> bool:
        nonlocal last_count, last_change
        count = count_running_builds()
        if count != last_count:
            last_count = count
            last_change = time.monotonic()
        return count >= needed_builds and time.monotonic() - last_change >= SECONDS_BEFORE_SHUTDOWN

    wait_for_condition(is_build_count_stable, timeout_seconds=300)
    print(f"{last_count} builds run at the start of the shutdown.")


def restart_server_during_builds(repository_names: list[str]) -> tuple[float, float]:
    store_paths = [path for name in repository_names for path in read_package_paths(name)]
    used_before = sum_builder_seconds_in_use()
    for name in repository_names:
        start_flake_build(name)
    wait_for_busy_builders_with_stable_builds()

    start = time.monotonic()
    restart_vm_on_same_cpu_threads(server, SECONDS_WITHOUT_SERVER)
    print(f"The server was ready {time.monotonic() - start} seconds after the start of its shutdown.")
    for name in repository_names:
        continue_flake_build_after_server_restart(name)
    wait_for_listed_packages(store_paths)
    seconds = time.monotonic() - start

    wait_for_condition(lambda: count_running_builds() == 0, LONGEST_BUILD_SECONDS)
    used_seconds = sum_builder_seconds_in_use() - used_before
    return seconds, used_seconds / sum(read_package_seconds(repository_names))


def measure(selected_input: str) -> None:
    results: list[tuple[float, float]] = []
    for repository_names in repository_names_by_round():
        results.append(restart_server_during_builds(repository_names))
        print(f"Seconds until all packages were finished and share of the needed builder time: {results[-1]}")
    seconds, builder_time_shares = zip(*results, strict=True)
    save_metric_value("seconds_from_server_shutdown_until_packages_finished", statistics.median(seconds))
    save_metric_value("used_share_of_needed_builder_time", statistics.mean(builder_time_shares) * 100)


def check(selected_input: str) -> None:
    for name in REPOSITORY_NAMES:
        verify_delivered_package(read_package_paths(name)[0])
