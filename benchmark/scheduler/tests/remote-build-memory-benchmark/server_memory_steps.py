# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


memory_before_kib = 0


def count_test_packages_in_result_machine_store() -> int:
    [machine] = running_vms_for_machine_name(PACKAGE_STORE_MACHINE_KIND)
    packages = machine.succeed("nix path-info --all").split()
    return sum(re.search(r"-sleep-package-\d+$", package) is not None for package in packages)


def prepare(selected_input: str) -> None:
    global memory_before_kib
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    set_builder_builds_enabled(False)
    sync_and_wait_for_vms_idle(machines_qemu)
    memory_before_kib = start_memory_log_and_return_initial_use(server)
    stop_memory_recording(server)
    queue_all_builds()
    assert count_test_packages_in_result_machine_store() == 0, "Packages of this test exist before the measurement."
    sync_and_wait_for_vms_idle(machines_qemu)


def measure(selected_input: str) -> None:
    memory_after_evaluation_kib = start_memory_log_and_return_initial_use(server)
    start = time.monotonic()
    build_evaluated_flakes()
    print(f"The builds took {time.monotonic() - start} seconds.")
    recorded_kib = stop_memory_recording(server)
    print(
        f"Memory use in KiB: {memory_before_kib} before the evaluation, {memory_after_evaluation_kib} after it,"
        f" then {recorded_kib[:: len(recorded_kib) // 20 + 1]}"
    )
    save_metric_value("peak_remote_build_total_memory_mib", max(recorded_kib) / 1024)
    save_metric_value("peak_remote_build_memory_increase_mib", (max(recorded_kib) - memory_before_kib) / 1024)


def check(selected_input: str) -> None:
    [name] = REPOSITORY_NAMES
    settings = json.loads(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{name}/sleep_settings.json"))
    expected, built = settings["packageCount"], count_test_packages_in_result_machine_store()
    assert built == expected, f"Expected {expected} packages, but found {built}."
