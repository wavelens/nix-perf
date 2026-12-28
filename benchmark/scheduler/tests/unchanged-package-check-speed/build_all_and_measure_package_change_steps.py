# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

MAX_SECONDS_PER_PACKAGE = 1
ROUND_COUNT = 5


def read_job_counts() -> dict[str, int]:
    counts: dict[str, int] = json.loads(
        client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/repository_job_counts.json")
    )
    return counts


def commit_and_build_package(repository_name: str) -> float:
    commit_new_input(repository_name, ["shared_input"])
    sync_and_wait_for_vms_idle(machines_qemu)
    timeout_seconds = read_job_counts()[repository_name] * MAX_SECONDS_PER_PACKAGE
    start = time.monotonic()
    evaluate_and_build_flake(repository_name, timeout_seconds)
    return time.monotonic() - start


def count_test_packages_in_result_machine_store(name_pattern: str) -> int:
    [machine] = running_vms_for_machine_name(PACKAGE_STORE_MACHINE_KIND)
    return int(machine.succeed(f"nix path-info --all | grep --count --extended-regexp -- '-{name_pattern}$'"))


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    for name, job_count in read_job_counts().items():
        evaluate_and_build_flake(name, job_count * MAX_SECONDS_PER_PACKAGE)
        commit_and_build_package(name)


def measure(selected_input: str) -> None:
    counts = read_job_counts()
    seconds: dict[str, list[float]] = {name: [] for name in REPOSITORY_NAMES}
    for round_number in range(ROUND_COUNT):
        for name in REPOSITORY_NAMES if round_number % 2 == 0 else reversed(REPOSITORY_NAMES):
            seconds[name].append(commit_and_build_package(name))

    medians = {name: sorted(values)[ROUND_COUNT // 2] for name, values in seconds.items()}
    for name, values in seconds.items():
        print(f"{counts[name]} unchanged packages: {values} seconds per commit")
    extra_seconds = medians["many-jobs"] - medians["few-jobs"]
    save_metric_value(
        "milliseconds_per_unchanged_job", extra_seconds * 1000 / (counts["many-jobs"] - counts["few-jobs"])
    )


def check(selected_input: str) -> None:
    expected = {
        "unchanged-package-[0-9]+": sum(read_job_counts().values()),
        "changed-package": len(REPOSITORY_NAMES) * (2 + ROUND_COUNT),
    }
    found = {pattern: count_test_packages_in_result_machine_store(pattern) for pattern in expected}
    assert found == expected, f"Expected these packages: {expected}, but found {found}."
