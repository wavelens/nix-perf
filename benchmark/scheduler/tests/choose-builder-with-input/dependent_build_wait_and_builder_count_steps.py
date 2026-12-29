# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 5
SIZES = ["large", "small"]
WAIT_COMMITS = [name for name in REPOSITORY_NAMES if name.startswith("wait-")]


def schedule_commit_builds(size: str) -> tuple[list[float], list[int]]:
    commits = [name for name in REPOSITORY_NAMES if name.startswith(f"{size}-")]
    for name in [*WAIT_COMMITS, *commits]:
        commit_new_input(name, ["input"])
    sync_and_wait_for_vms_idle(machines_qemu)
    known_attempts = read_build_attempts()

    for name in WAIT_COMMITS:
        start_flake_build(name)
    wait_for_condition(
        lambda: len(read_build_attempts()) == len(known_attempts) + len(WAIT_COMMITS), timeout_seconds=300
    )
    for name in commits:
        start_flake_build(name)
    wait_until_commits_succeed([*WAIT_COMMITS, *commits])

    attempts = [attempt for attempt in read_build_attempts() if attempt not in known_attempts]
    attempt_by_package = {attempt.package: attempt for attempt in attempts}
    assert len(attempts) == len(attempt_by_package), f"The builders built a package twice: {attempts}"
    waits = []
    builder_counts = []
    for package, dependent in attempt_by_package.items():
        if package.endswith("-dependent"):
            dependency = attempt_by_package[package.replace("-dependent", "-dependency")]
            assert dependency.end is not None, f"The build of {dependency.package} has no recorded end."
            assert dependent.start > dependency.end, f"{package} started before its dependency was built: {attempts}"
            waits.append(dependent.start - dependency.end)
            builder_counts.append(len({dependency.builder, dependent.builder}))
            print(f"{package}: {waits[-1]:.2f} seconds, built on {dependent.builder}, needs {dependency.builder}")
    assert len(waits) == len(commits), f"The builders didn't build every package: {attempts}"
    print(f"Other builds ran on {sorted(attempt.builder for attempt in attempts if attempt.package.startswith('wait-'))}")
    return waits, builder_counts


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    set_vm_clocks_to_host(running_vms_for_machine_name("builder"))
    wait_for_ci_and_builder()
    schedule_commit_builds("small")


def measure(selected_input: str) -> None:
    waits: dict[str, list[float]] = {size: [] for size in SIZES}
    builder_counts: dict[str, list[int]] = {size: [] for size in SIZES}
    for round_number in range(ROUND_COUNT):
        for size in SIZES if round_number % 2 == 0 else reversed(SIZES):
            round_waits, round_builder_counts = schedule_commit_builds(size)
            waits[size] += round_waits
            builder_counts[size] += round_builder_counts
    save_metric_value("avg_builders_large_dependency", statistics.mean(builder_counts["large"]))
    for size in SIZES:
        save_metric_value(f"wait_seconds_{size}_dependency", statistics.mean(waits[size]))


def check(selected_input: str) -> None:
    pass
