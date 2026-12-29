# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

SECONDS_UNTIL_SCHEDULER_KNOWS_DISK_SPACE = 90


def read_free_disk_mib(vm: Any) -> int:
    return int(vm.succeed("df --block-size=1M --output=avail /nix/store | tail --lines=1"))


def fill_disk_until_free_mib(vm: Any, free_mib: int) -> None:
    vm.succeed(f"fallocate --length {read_free_disk_mib(vm) - free_mib}MiB /var/lib/large-file")


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    fill_disk_until_free_mib(builder1, FREE_DISK_MIB)
    time.sleep(SECONDS_UNTIL_SCHEDULER_KNOWS_DISK_SPACE)
    print({builder.name: read_free_disk_mib(builder) for builder in running_vms_for_machine_name("builder")})
    sync_and_wait_for_vms_idle(machines_qemu)


def measure(selected_input: str) -> None:
    start = time.monotonic()
    start_flake_build(REPOSITORY_NAMES[0])
    try:
        wait_until_commits_succeed(REPOSITORY_NAMES)
        seconds = time.monotonic() - start
    finally:
        attempts = read_build_attempts()
        print(f"Builds: {attempts}")
    save_metric_value("seconds_until_packages_built", seconds)
    save_metric_value("started_builds_per_package", len(attempts) / len({attempt.package for attempt in attempts}))


def check(selected_input: str) -> None:
    for store_path in read_package_paths(REPOSITORY_NAMES[0]).values():
        verify_delivered_package(store_path)
