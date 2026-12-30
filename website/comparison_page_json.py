# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import math
from collections.abc import Collection, Mapping, Sequence
from statistics import median
from typing import Any

from agent.benchmark_definition import Metric
from agent.comparison import ComparisonStatement, ToolComparison
from agent.measurements import Measurement
from agent.result_folders import PUBLISHED_SOURCES, RunSource
from agent.tool_run_comparison import TestToolResults

SOURCE_LABELS = {
    RunSource.LOCAL: "Incomplete Benchmark",
    RunSource.AWS_TRIAL: "Trial on AWS, not a result",
    RunSource.AWS_PUBLISHED: "Published",
    RunSource.GRADIENT_TRIAL: "Trial on an exec worker, not a result",
    RunSource.GRADIENT_PUBLISHED: "Published",
}
PUBLISHED_SOURCE_NAMES = sorted(str(source) for source in PUBLISHED_SOURCES)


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
        case ComparisonStatement.FAILED_MEASUREMENTS:
            return f"Missing measurements for {first} and {second}"
        case ComparisonStatement.NOISE_MEASUREMENTS_UNAVAILABLE:
            return f"Can't compare {first} and {second} without a noise check"
        case ComparisonStatement.NOT_COMPARABLE:
            return f"Can't compare {first} and {second} because the computers, inputs, or test versions differ"
        case ComparisonStatement.SINGLE_MACHINE_SET:
            return f"One machine set is not enough to compare {first} and {second}"
        case _:
            return f"No clear difference between {first} and {second}"


def write_noise_sentence(noise: ToolComparison | None, metric: Metric, has_tool_pairs: bool) -> str | None:
    if noise is None or noise.ratio is None or noise.largest_allowed_ratio <= metric.smallest_relevant_difference_ratio:
        return None
    tool, ratio = noise.first_tool, f"{noise.largest_allowed_ratio:.2f}×"
    if noise.lower is None:
        return f"The two measurements of {tool} differ by {ratio}."
    average = f"The two measurements of {tool} differ by up to {ratio} on average across all machine sets (95% confidence)."
    return f"{average} Only larger differences between tools count." if has_tool_pairs else average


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


def results_badge_text(results: TestToolResults) -> str:
    published = [run.description.source.is_published for run in results.distinct_runs_newest_first]
    if any(published) and not all(published):
        return "Partly published"
    return SOURCE_LABELS[results.newest_run.description.source]


def tool_results_to_page_json(
    results: TestToolResults, type_tools: Collection[str], relevance_descriptions: Mapping[str, str]
) -> dict[str, Any]:
    positions = {tool: number for number, tool in enumerate(sorted({*type_tools, *results.runs}), start=1)}
    warnings = results.warning_reasons()
    metrics = {}
    for name, metric in sorted(results.metrics.items()):
        comparisons = [item for item in results.comparisons if item.metric == name]
        noise_sentences = [
            write_noise_sentence(noise_checks.get(name), metric, bool(comparisons))
            for noise_checks in results.noise_check_results.values()
        ]
        metrics[name] = {
            "unit": metric.unit,
            "better": metric.better,
            "relevance": relevance_descriptions.get(name, metric.relevance_description),
            "tools": {
                tool: tool_metric_summary(
                    tool,
                    results.tool_metric_values(tool, name) or [],
                    name,
                    metric,
                    results.required_ratio(tool, name) > metric.smallest_relevant_difference_ratio,
                )
                for tool in sorted(results.runs)
            },
            "repeatToolNoiseCheck": " ".join(dict.fromkeys(filter(None, noise_sentences))) or None,
            "comparisons": [
                {
                    "tools": [item.first_tool, item.second_tool],
                    "ratio": item.ratio,
                    "interval": None if item.lower is None else [item.lower, item.upper],
                    "requiredRatio": None if math.isinf(item.required_ratio) else item.required_ratio,
                    "statement": item.statement,
                    "sentence": write_tool_comparison_sentence(item, metric),
                }
                for item in comparisons
            ],
        }
    return {
        "tools": [
            {
                "name": tool,
                "version": run.benchmark.tools[tool].version,
                "color": positions[tool],
                "warning": ". ".join(warnings.get(tool, [])),
                "comparableGroup": next(
                    number for number, tools in enumerate(results.comparable_tool_groups) if tool in tools
                ),
            }
            for tool, run in sorted(results.runs.items())
        ],
        "metrics": metrics,
    }
