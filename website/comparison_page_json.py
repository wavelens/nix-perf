# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from collections.abc import Collection, Sequence
from statistics import median
from typing import Any

from agent.benchmark_definition import DUPLICATE_SUFFIX, Metric
from agent.comparison import ComparisonStatement, ToolComparison
from agent.measurements import Measurement
from agent.result_folders import LoadedRun, RunSource

SOURCE_LABELS = {
    RunSource.LOCAL: "Local example, not a result",
    RunSource.AWS_TRIAL: "Trial on AWS, not a result",
    RunSource.AWS_PUBLISHED: "Published",
}


def format_number(value: float) -> str:
    return f"{value:,.0f}" if value >= 100 else f"{value:#.3g}"


def write_tool_comparison_sentence(comparison: ToolComparison, metric: Metric) -> str:
    first, second = comparison.first_tool, comparison.second_tool
    match comparison.statement:
        case ComparisonStatement.BETTER | ComparisonStatement.WORSE if comparison.ratio is not None:
            is_first = comparison.statement == ComparisonStatement.BETTER
            better, worse = (first, second) if is_first else (second, first)
            ratio = comparison.ratio if is_first else 1 / comparison.ratio
            if metric.better == "lower":
                share = "more than 99%" if ratio < 0.01 else f"{1 - ratio:.0%}"
                return f"{better} needs {share} fewer {metric.unit} than {worse}"
            return f"{better} reaches {ratio - 1:.0%} more {metric.unit} than {worse}"
        case ComparisonStatement.NO_RELEVANT_DIFFERENCE:
            return f"{first} and {second} differ by less than {metric.smallest_relevant_difference:.0%}"
        case ComparisonStatement.INVALID:
            return f"Too noisy to compare {first} and {second}"
        case ComparisonStatement.FAILED_MEASUREMENTS:
            return f"Missing measurements for {first} and {second}"
        case ComparisonStatement.NOISE_MEASUREMENTS_UNAVAILABLE:
            return f"Can't compare {first} and {second} without a noise check"
        case ComparisonStatement.SINGLE_MACHINE_SET:
            return f"One machine set is not enough to compare {first} and {second}"
        case _:
            return f"No clear difference between {first} and {second}"


def write_noise_sentence(noise: ToolComparison, metric: Metric) -> str:
    limit = f"{metric.smallest_relevant_difference:.0%}"
    match noise.statement:
        case ComparisonStatement.NO_RELEVANT_DIFFERENCE:
            return f"Noise check passed: {noise.first_tool} differs from itself by less than {limit}."
        case ComparisonStatement.FAILED_MEASUREMENTS:
            return "No noise check: some of its measurements failed or are missing."
        case ComparisonStatement.SINGLE_MACHINE_SET:
            return "No noise check: this run has only one machine set."
        case _:
            return (
                f"Noise check failed: {noise.first_tool} against itself gives "
                f"{noise.lower:.2f}× to {noise.upper:.2f}×. Less than {limit} is allowed."
            )


def write_tool_metric_sentence(
    tool: str, values: Sequence[float], failed: int, metric: Metric, is_noisy: bool
) -> str:
    if failed:
        return f"{tool} failed {failed} of {failed + len(values)} measurements"
    if not values:
        return f"No measurements for {tool}"
    verb = "needs" if metric.better == "lower" else "reaches"
    lowest, highest = format_number(min(values)), format_number(max(values))
    amount = f"{lowest} to {highest}" if is_noisy and lowest != highest else format_number(median(values))
    return f"{tool} {verb} {amount} {metric.unit}"


def tool_metric_summary(
    tool: str, measurements: Sequence[Measurement], metric_name: str, metric: Metric, is_noisy: bool
) -> dict[str, Any]:
    successful = [measurement for measurement in measurements if measurement.failure is None]
    values = [measurement.metrics[metric_name] for measurement in successful]
    machine_sets = sorted({measurement.machine_set for measurement in successful})
    return {
        "sentence": write_tool_metric_sentence(tool, values, len(measurements) - len(values), metric, is_noisy),
        "median": median(values) if values else None,
        "lowest": min(values, default=None),
        "highest": max(values, default=None),
        "text": {
            "median": format_number(median(values)) if values else "-",
            "lowest": format_number(min(values)) if values else "-",
            "highest": format_number(max(values)) if values else "-",
        },
        "successful": len(values),
        "failed": len(measurements) - len(values),
        "machineSets": [
            [number + 1, median(item.metrics[metric_name] for item in successful if item.machine_set == number)]
            for number in machine_sets
        ],
        "measurements": [[item.metrics[metric_name], item.machine_set + 1, item.input] for item in successful],
    }


def run_to_json_dict(run: LoadedRun, type_tools: Collection[str], runs_folder: str | None) -> dict[str, Any]:
    benchmark = run.benchmark
    positions = {tool: number for number, tool in enumerate(sorted({*type_tools, *benchmark.tools}), start=1)}
    comparisons = run.compare_tools()
    noisy_metrics = {
        item.metric
        for item in comparisons
        if item.second_tool.endswith(DUPLICATE_SUFFIX) and item.statement != ComparisonStatement.NO_RELEVANT_DIFFERENCE
    }
    own_measurements = {
        tool: [measurement for measurement in run.measurements if measurement.tool == tool]
        for tool in benchmark.tool_labels
    }
    return {
        "date": run.description.started[:10],
        "isPublished": run.description.source == RunSource.AWS_PUBLISHED,
        "source": SOURCE_LABELS[run.description.source],
        "isFinished": run.description.finished is not None,
        "measurementCount": len(run.measurements),
        "link": None if runs_folder is None else f"{runs_folder}{run.description.name}/index.html",
        "tools": [
            {
                "id": label,
                "name": label.replace(DUPLICATE_SUFFIX, " again"),
                "version": benchmark.tool_with_label(label).version,
                "color": positions[label.removesuffix(DUPLICATE_SUFFIX)],
                "isNoiseCheck": label.endswith(DUPLICATE_SUFFIX),
            }
            for label in benchmark.tool_labels
        ],
        "metrics": {
            name: {
                "unit": metric.unit,
                "better": metric.better,
                "smallestRelevantDifference": metric.smallest_relevant_difference,
                "tools": {
                    tool: tool_metric_summary(tool, own, name, metric, name in noisy_metrics)
                    for tool, own in own_measurements.items()
                },
                "comparisons": [
                    {
                        "tools": [item.first_tool, item.second_tool],
                        "ratio": item.ratio,
                        "interval": None if item.lower is None else [item.lower, item.upper],
                        "statement": item.statement,
                        "isNoiseCheck": item.second_tool.endswith(DUPLICATE_SUFFIX),
                        "sentence": write_noise_sentence(item, metric)
                        if item.second_tool.endswith(DUPLICATE_SUFFIX)
                        else write_tool_comparison_sentence(item, metric),
                    }
                    for item in comparisons
                    if item.metric == name
                ],
            }
            for name, metric in sorted(benchmark.metrics.items())
        },
    }


def test_to_json_dict(
    test: str,
    name: str,
    description: str,
    run: LoadedRun | None,
    type_tools: Collection[str] = (),
    runs_folder: str | None = None,
) -> dict[str, Any]:
    return {
        "test": test,
        "name": name,
        "description": description,
        "run": None if run is None else run_to_json_dict(run, type_tools, runs_folder),
    }
