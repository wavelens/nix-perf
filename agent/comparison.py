# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum, auto
from itertools import combinations
from statistics import fmean, median, stdev

from scipy.stats import t as student_t

from agent.benchmark_definition import DuplicateToolLabels, Metric
from agent.measurements import Measurement

CONFIDENCE_LEVEL = 0.95


class ComparisonStatement(StrEnum):
    BETTER = auto()
    WORSE = auto()
    NO_RELEVANT_DIFFERENCE = auto()
    UNCLEAR = auto()
    INVALID = auto()
    FAILED_MEASUREMENTS = auto()
    NOISE_MEASUREMENTS_UNAVAILABLE = auto()
    SINGLE_MACHINE_SET = auto()


@dataclass(frozen=True)
class ToolComparison:
    metric: str
    first_tool: str
    second_tool: str
    ratio: float | None
    lower: float | None
    upper: float | None
    statement: ComparisonStatement


def ratio_confidence_interval(log_ratios: Sequence[float]) -> tuple[float, float, float]:
    center = fmean(log_ratios)
    count = len(log_ratios)
    if count < 2:
        return math.exp(center), 0.0, math.inf
    quantile = student_t.ppf((1 + CONFIDENCE_LEVEL) / 2, count - 1)
    margin = float(quantile) * stdev(log_ratios) / math.sqrt(count)
    return math.exp(center), math.exp(center - margin), math.exp(center + margin)


def median_metric_by_machine_set_and_input(
    measurements: Sequence[Measurement], metric: str
) -> dict[int, dict[str, float]]:
    values: dict[int, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for measurement in measurements:
        values[measurement.machine_set][measurement.input].append(measurement.metrics[metric])
    return {key: {name: median(found) for name, found in inputs.items()} for key, inputs in values.items()}


def pick_statement_from_ratio_interval(lower: float, upper: float, metric: Metric) -> ComparisonStatement:
    limit = 1 + metric.smallest_relevant_difference
    if 1 / limit <= lower and upper <= limit:
        return ComparisonStatement.NO_RELEVANT_DIFFERENCE
    if upper < 1 / limit:
        return ComparisonStatement.BETTER if metric.better == "lower" else ComparisonStatement.WORSE
    if lower > limit:
        return ComparisonStatement.WORSE if metric.better == "lower" else ComparisonStatement.BETTER
    return ComparisonStatement.UNCLEAR


def compare_measurements(
    metric_name: str,
    metric: Metric,
    first: str,
    first_measurements: Sequence[Measurement],
    second: str,
    second_measurements: Sequence[Measurement],
    is_complete: bool,
) -> ToolComparison:
    first_own = [item for item in first_measurements if item.tool == first]
    second_own = [item for item in second_measurements if item.tool == second]
    if not is_complete or any(item.failure is not None for item in (*first_own, *second_own)):
        return ToolComparison(metric_name, first, second, None, None, None, ComparisonStatement.FAILED_MEASUREMENTS)
    first_medians = median_metric_by_machine_set_and_input(first_own, metric_name)
    second_medians = median_metric_by_machine_set_and_input(second_own, metric_name)
    log_ratios = [
        fmean(math.log(value / second_medians[number][key]) for key, value in inputs.items())
        for number, inputs in sorted(first_medians.items())
    ]
    ratio, lower, upper = ratio_confidence_interval(log_ratios)
    if len(log_ratios) == 1:
        return ToolComparison(metric_name, first, second, ratio, None, None, ComparisonStatement.SINGLE_MACHINE_SET)
    statement = pick_statement_from_ratio_interval(lower, upper, metric)
    return ToolComparison(metric_name, first, second, ratio, lower, upper, statement)


def compare_tool_pairs(
    measurements: Sequence[Measurement],
    tools: Sequence[str],
    metrics: Mapping[str, Metric],
    noise_checks: Mapping[str, ToolComparison],
    is_complete: bool,
) -> list[ToolComparison]:
    comparisons = []
    for name in sorted(metrics):
        noise = noise_checks.get(name)
        for first, second in combinations(tools, 2):
            comparison = compare_measurements(name, metrics[name], first, measurements, second, measurements, is_complete)
            statement = comparison.statement
            if statement not in (ComparisonStatement.FAILED_MEASUREMENTS, ComparisonStatement.SINGLE_MACHINE_SET):
                if noise is None or noise.statement == ComparisonStatement.FAILED_MEASUREMENTS:
                    statement = ComparisonStatement.NOISE_MEASUREMENTS_UNAVAILABLE
                elif noise.statement != ComparisonStatement.NO_RELEVANT_DIFFERENCE:
                    statement = ComparisonStatement.INVALID
            if statement != comparison.statement:
                comparison = ToolComparison(name, first, second, None, None, None, statement)
            comparisons.append(comparison)
    return comparisons
