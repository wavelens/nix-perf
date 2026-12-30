# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

COMMIT_TIMEOUT_SECONDS = 1800


def measure_commit_build_times(repository_name: str) -> tuple[float, float]:
    sync_and_wait_for_vms_idle([server])
    evaluate_and_build_flake(repository_name, COMMIT_TIMEOUT_SECONDS)
    packages = read_package_paths(repository_name)
    attempts = [attempt for attempt in read_build_attempts() if attempt.package in packages]
    assert sorted(attempt.package for attempt in attempts) == sorted(packages), (
        f"The builders started {len(attempts)} builds for {len(packages)} packages."
    )
    kvm_builders = {attempt.builder for attempt in attempts if attempt.package.endswith("-kvm")}
    assert kvm_builders <= {"builder1"}, f"Packages that need KVM were built on {kvm_builders}."

    ends = {attempt.package: attempt.end for attempt in attempts if attempt.end is not None}
    assert len(ends) == len(packages), f"{len(packages) - len(ends)} builds have no recorded end."
    first_start = min(attempt.start for attempt in attempts)
    normal_attempts = [attempt for attempt in attempts if attempt.package.endswith("-normal")]
    on_kvm_builder = sum(attempt.builder == "builder1" for attempt in normal_attempts)
    print(f"{repository_name}: {on_kvm_builder} of {len(normal_attempts)} normal packages built on the builder with KVM")
    last_normal_end = max(ends[attempt.package] for attempt in normal_attempts)
    return last_normal_end - first_start, max(ends.values()) - first_start


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    set_vm_clocks_to_host(running_vms_for_machine_name("builder"))


def measure(selected_input: str) -> None:
    results = [measure_commit_build_times(name) for name in REPOSITORY_NAMES]
    print(f"Seconds: normal packages and whole commit {results}")
    normal_seconds, commit_seconds = zip(*results, strict=True)
    save_metric_value("commit_packages_without_kvm_build_seconds", statistics.median(normal_seconds))
    save_metric_value("commit_all_packages_build_seconds", statistics.median(commit_seconds))


def check(selected_input: str) -> None:
    pass
