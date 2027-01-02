# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def read_dependency_build_counts() -> dict[str, Any]:
    counts: dict[str, Any] = json.loads(
        client.succeed(f"cat {REPOSITORIES_DIRECTORY}/flake1/dependency_build_counts.json")
    )
    return counts


def count_dependencies_on_builder() -> int:
    direct_dependencies = "nix path-info --all | grep -E -- '-dependency-group-[0-9]+$'"
    return int(builder.succeed(f"nix-store --query --requisites $({direct_dependencies}) | wc --lines"))


def measure(selected_input: str) -> None:
    counts = read_dependency_build_counts()
    dependencies_per_chain = [
        group_count * counts["packagesPerDependencyGroup"] for group_count in counts["dependencyGroupCountsPerChain"]
    ]
    # The smaller flake of the test mode names the dependency counts of the normal flake, so the metrics keep their names.
    metric_counts = counts.get("metricDependencyCountsPerChain", dependencies_per_chain)
    milliseconds = measure_milliseconds_between_build_starts(dependencies_per_chain, counts["buildsPerChain"])
    for dependencies, metric_count in zip(dependencies_per_chain, metric_counts, strict=True):
        save_metric_value(f"milliseconds_per_build_{metric_count}_dependencies", milliseconds[dependencies])


def check(selected_input: str) -> None:
    counts = read_dependency_build_counts()
    expected = max(counts["dependencyGroupCountsPerChain"]) * counts["packagesPerDependencyGroup"]
    found = count_dependencies_on_builder()
    assert found == expected, f"Expected {expected} dependencies on the builder, but found {found}."
