# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 3
PORT_WITH_PACKAGES = 443
NIXOS_CONFIG_PATHS_BY_METRIC_PREFIX = {
    "five_caches": "/run/booted-system/specialisation/four-additional-remote-binary-caches",
    "one_cache": "/run/booted-system",
}
[REPOSITORY_NAME] = REPOSITORY_NAMES


def switch_nixos_and_wait_for_ci(system: str) -> None:
    for machine in [server, *running_vms_for_machine_name("builder")]:
        machine.succeed(f"{system}/bin/switch-to-configuration test")
    wait_for_ci_and_builder()


def count_requests_per_remote_cache() -> dict[int, int]:
    counts = client.succeed("grep narinfo /var/log/nginx/access.log | cut --delimiter=' ' --fields=1 | sort | uniq --count")
    return {int(port): int(count) for count, port in (line.split() for line in counts.splitlines())}


def commit_and_build_package(metric_prefix: str) -> tuple[float, float]:
    commit_new_input(REPOSITORY_NAME, ["input"])
    build_signed_dependencies(REPOSITORY_NAME)
    dependency_count = int(client.succeed("wc --lines < /tmp/packages"))
    client.succeed("truncate --size=0 /var/log/nginx/access.log")
    sync_and_wait_for_vms_idle(machines_qemu)
    start = time.monotonic()
    evaluate_and_build_flake(REPOSITORY_NAME, timeout_seconds=1200)
    elapsed_seconds = time.monotonic() - start

    requests = count_requests_per_remote_cache()
    print(f"{metric_prefix}: {elapsed_seconds} seconds, requests per port: {requests}")
    assert requests.get(PORT_WITH_PACKAGES, 0) >= dependency_count, (
        f"The tool should ask the cache for {dependency_count} dependencies, but the requests per port are {requests}."
    )
    assert metric_prefix == "five_caches" or len(requests) == 1, (
        f"The tool should ask only one cache, but the requests per port are {requests}."
    )
    return elapsed_seconds, sum(requests.values()) / dependency_count


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    commit_and_build_package("one_cache")


def measure(selected_input: str) -> None:
    results: dict[str, list[tuple[float, float]]] = {prefix: [] for prefix in NIXOS_CONFIG_PATHS_BY_METRIC_PREFIX}
    for _ in range(ROUND_COUNT):
        for metric_prefix, system in NIXOS_CONFIG_PATHS_BY_METRIC_PREFIX.items():
            switch_nixos_and_wait_for_ci(system)
            commit_and_build_package(metric_prefix)
            results[metric_prefix].append(commit_and_build_package(metric_prefix))

    print(f"Seconds and requests per dependency of each commit: {results}")
    for metric_prefix, commits in results.items():
        median_seconds = statistics.median(seconds for seconds, _ in commits)
        save_metric_value(f"{metric_prefix}_thousand_dependencies_seconds", median_seconds)
    save_metric_value(
        "five_caches_requests_per_dependency", statistics.median(requests for _, requests in results["five_caches"])
    )


def check(selected_input: str) -> None:
    pass
