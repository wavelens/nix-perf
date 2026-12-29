# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

SECONDS_BEFORE_REMOVAL = 10


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    sync_and_wait_for_vms_idle(machines_qemu)


def measure(selected_input: str) -> None:
    package_count = len(read_package_paths(REPOSITORY_NAMES[0]))
    start_flake_build(REPOSITORY_NAMES[0])
    wait_for_condition(lambda: len(read_build_attempts()) == package_count, timeout_seconds=300)
    time.sleep(SECONDS_BEFORE_REMOVAL)

    attempts = read_build_attempts()
    assert all(attempt.end is None for attempt in attempts), f"A build ended before the builder was gone: {attempts}"
    builders = [attempt.builder for attempt in attempts]
    busiest_builder = max(running_vms_for_machine_name("builder"), key=lambda builder: builders.count(builder.name))
    print(f"{busiest_builder.name} disappears with {builders.count(busiest_builder.name)} of {package_count} builds.")

    start = time.monotonic()
    destroy_builder_vm(busiest_builder)
    print(f"{busiest_builder.name} was off after {time.monotonic() - start:.1f} seconds.")
    wait_until_commits_succeed(REPOSITORY_NAMES)
    save_metric_value("seconds_from_builder_gone_until_packages_built", time.monotonic() - start)
    print(f"Builds on the other builder: {read_build_attempts()}")


def check(selected_input: str) -> None:
    for store_path in read_package_paths(REPOSITORY_NAMES[0]).values():
        verify_delivered_package(store_path)
