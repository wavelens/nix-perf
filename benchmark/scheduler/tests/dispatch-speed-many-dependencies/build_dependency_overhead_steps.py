# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

BUILD_TIMEOUT_SECONDS = 3600
ROUND_COUNT = 7


def read_dependency_build_counts() -> dict[str, Any]:
    counts: dict[str, Any] = json.loads(
        client.succeed(f"cat {REPOSITORIES_DIRECTORY}/flake1/dependency_build_counts.json")
    )
    return counts


def count_dependencies_on_builder() -> int:
    direct_dependencies = "nix path-info --all | grep -E -- '-dependency-group-[0-9]+$'"
    return int(builder.succeed(f"nix-store --query --requisites $({direct_dependencies}) | wc --lines"))


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    evaluate_and_build_flake("flake1", BUILD_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    [package_machine] = running_vms_for_machine_name(PACKAGE_STORE_MACHINE_KIND)
    counts = read_dependency_build_counts()
    builds_per_chain = counts["buildsPerChain"]
    dependencies_per_chain = [
        group_count * counts["packagesPerDependencyGroup"] for group_count in counts["dependencyGroupCountsPerChain"]
    ]
    milliseconds: dict[int, list[float]] = {dependencies: [] for dependencies in dependencies_per_chain}
    for _ in range(ROUND_COUNT):
        commit_new_input("flake1", ["input"])
        package = client.succeed(f"nix eval --raw {REPOSITORIES_DIRECTORY}/flake1#hydraJobs.job.outPath")
        sync_and_wait_for_vms_idle(machines_qemu)
        evaluate_and_build_flake("flake1", BUILD_TIMEOUT_SECONDS)
        start_times = [float(line) for line in package_machine.succeed(f"cat {package}").split()]
        assert len(start_times) == builds_per_chain * len(dependencies_per_chain), "Some start times are missing."
        seconds = {dependencies: 0.0 for dependencies in milliseconds}
        for chain, dependencies in enumerate(dependencies_per_chain):
            chain_start_times = start_times[chain * builds_per_chain : (chain + 1) * builds_per_chain]
            seconds[dependencies] += chain_start_times[-1] - chain_start_times[0]
        for dependencies, total in seconds.items():
            build_count = dependencies_per_chain.count(dependencies) * (builds_per_chain - 1)
            milliseconds[dependencies].append(total * 1000 / build_count)

    medians = {dependencies: sorted(values)[ROUND_COUNT // 2] for dependencies, values in milliseconds.items()}
    for dependencies in sorted(milliseconds):
        print(f"{dependencies} dependencies: {milliseconds[dependencies]} ms between two starts")
        if dependencies > 0:
            metric = f"extra_milliseconds_per_build_{dependencies}_dependencies"
            save_metric_value(metric, medians[dependencies] - medians[0])


def check(selected_input: str) -> None:
    counts = read_dependency_build_counts()
    expected = max(counts["dependencyGroupCountsPerChain"]) * counts["packagesPerDependencyGroup"]
    found = count_dependencies_on_builder()
    assert found == expected, f"Expected {expected} dependencies on the builder, but found {found}."
