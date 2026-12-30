# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 3


def read_failure_settings() -> dict[str, Any]:
    settings: dict[str, Any] = json.loads(
        client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/failure_settings.json")
    )
    return settings


def check_dependent_packages_failed() -> None:
    waiting_packages = count_waiting_packages()
    expected = read_failure_settings()["dependentCountsByRepo"][REPOSITORY_NAMES[0]]
    assert waiting_packages == expected, f"{waiting_packages} packages waited instead of {expected}."
    [machine] = running_vms_for_machine_name(PACKAGE_STORE_MACHINE_KIND)
    built = [path for path in machine.succeed("nix path-info --all").splitlines() if not path.endswith(".drv")]
    built_dependents = [path for path in built if "-dependent-package-" in path]
    assert not built_dependents, f"The builder built packages that depend on the failed package: {built_dependents[:3]}"


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()


def measure(selected_input: str) -> None:
    [name] = REPOSITORY_NAMES
    delays = []
    for _ in range(ROUND_COUNT):
        commit_new_input(name, ["input"])
        set_builder_builds_enabled(False)
        queue_all_builds()
        server.succeed("sync")
        sync_and_wait_for_vms_idle([client, builder])
        release_time = float(builder.succeed("date +%s.%N"))
        release_and_wait_for_failures()
        report_time = float(builder.succeed("date +%s.%N"))
        check_dependent_packages_failed()
        attempts = [attempt for attempt in read_build_attempts() if attempt.start >= release_time]
        print(f"Released at {release_time}, reported at {report_time} seconds, builds: {attempts}")
        first_failure_time = min(attempt.end for attempt in attempts if attempt.end is not None)
        delays.append(report_time - first_failure_time)
    save_metric_value("dependency_failure_to_commit_failure_ms", statistics.median(delays) * 1000)


def check(selected_input: str) -> None:
    pass
