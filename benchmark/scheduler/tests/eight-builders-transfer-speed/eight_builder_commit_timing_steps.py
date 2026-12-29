# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 5
COMMITS = {
    "with_files": [name for name in REPOSITORY_NAMES if not name.startswith("deleted-")],
    "without_files": [name for name in REPOSITORY_NAMES if name.startswith("deleted-")],
}


def build_commits_and_return_seconds(repository_names: list[str]) -> float:
    packages: list[str] = []
    for name in repository_names:
        commit_new_input(name, ["input"])
        read_paths = "jobs: builtins.concatStringsSep \" \" (map (job: job.outPath) (builtins.attrValues jobs))"
        flake = f"{REPOSITORIES_DIRECTORY}/{name}#hydraJobs"
        packages += client.succeed(f"nix eval --raw {flake} --apply {shlex.quote(read_paths)}").split()
    sync_and_wait_for_vms_idle(machines_qemu)
    start = time.monotonic()
    for name in repository_names:
        start_flake_build(name)
    wait_until_commits_succeed(repository_names)
    seconds = time.monotonic() - start

    check_packages_listed(packages)
    verify_delivered_package(packages[-1])
    return seconds


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    for commits in COMMITS.values():
        build_commits_and_return_seconds(commits)


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {kind: [] for kind in COMMITS}
    for round_number in range(ROUND_COUNT):
        for kind in COMMITS if round_number % 2 == 0 else reversed(COMMITS):
            seconds[kind].append(build_commits_and_return_seconds(COMMITS[kind]))
    print(f"Seconds until all commits were built: {seconds}")
    for kind, values in seconds.items():
        save_metric_value(f"eight_commits_{kind}_seconds", statistics.median(values))


def check(selected_input: str) -> None:
    pass
