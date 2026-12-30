# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import math
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum, auto
from itertools import combinations
from statistics import fmean, median, stdev, variance

from scipy.stats import t as student_t

from agent.benchmark_definition import Metric
from agent.measurements import Measurement

CONFIDENCE_LEVEL = 0.95


class ComparisonStatement(StrEnum):
    BETTER = auto()
    WORSE = auto()
    NO_RELEVANT_DIFFERENCE = auto()
    UNCLEAR = auto()
    FAILED_MEASUREMENTS = auto()
    NOISE_MEASUREMENTS_UNAVAILABLE = auto()
    SINGLE_MACHINE_SET = auto()
    NOT_COMPARABLE = auto()


@dataclass(frozen=True)
class ToolComparison:
    metric: str
    first_tool: str
    second_tool: str
    ratio: float | None
    lower: float | None
    upper: float | None
    statement: ComparisonStatement
    required_ratio: float

    @property
    def largest_allowed_ratio(self) -> float:
        if self.ratio is None:
            return math.inf
        return max(self.upper or self.ratio, 1 / (self.lower or self.ratio))


def required_ratio(metric: Metric, noise: ToolComparison | None) -> float:
    return math.inf if noise is None else max(metric.smallest_relevant_difference_ratio, noise.largest_allowed_ratio)


def ratio_confidence_interval(log_ratios: Sequence[float]) -> tuple[float, float, float]:
    center = fmean(log_ratios)
    count = len(log_ratios)
    if count < 2:
        return math.exp(center), 0.0, math.inf
    quantile = student_t.ppf((1 + CONFIDENCE_LEVEL) / 2, count - 1)
    margin = float(quantile) * stdev(log_ratios) / math.sqrt(count)
    return math.exp(center), math.exp(center - margin), math.exp(center + margin)


def independent_ratio_confidence_interval(
    first_logs: Sequence[float], second_logs: Sequence[float]
) -> tuple[float, float, float]:
    """Welch's t-interval for the ratio of two geometric means from different computers."""
    center = fmean(first_logs) - fmean(second_logs)
    if min(len(first_logs), len(second_logs)) < 2:
        return math.exp(center), 0.0, math.inf
    parts = [(variance(logs) / len(logs), len(logs) - 1) for logs in (first_logs, second_logs)]
    total = sum(part for part, _ in parts)
    if total == 0:
        return math.exp(center), math.exp(center), math.exp(center)
    degrees_of_freedom = total**2 / sum(part**2 / degrees for part, degrees in parts)
    margin = float(student_t.ppf((1 + CONFIDENCE_LEVEL) / 2, degrees_of_freedom)) * math.sqrt(total)
    return math.exp(center), math.exp(center - margin), math.exp(center + margin)


def median_metric_by_machine_set_and_input(
    measurements: Sequence[Measurement], metric: str
) -> dict[int, dict[str, float]]:
    values: dict[int, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for measurement in measurements:
        values[measurement.machine_set][measurement.input].append(measurement.metrics[metric])
    return {key: {name: median(found) for name, found in inputs.items()} for key, inputs in values.items()}


def pick_statement_from_ratio_interval(
    lower: float, upper: float, metric: Metric, limit: float
) -> ComparisonStatement:
    is_noisy = limit > metric.smallest_relevant_difference_ratio
    if 1 / limit <= lower and upper <= limit:
        return ComparisonStatement.UNCLEAR if is_noisy else ComparisonStatement.NO_RELEVANT_DIFFERENCE
    if upper < 1 / limit:
        return ComparisonStatement.BETTER if metric.better == "lower" else ComparisonStatement.WORSE
    if lower > limit:
        return ComparisonStatement.WORSE if metric.better == "lower" else ComparisonStatement.BETTER
    return ComparisonStatement.UNCLEAR


def build_tool_comparison(
    metric_name: str,
    metric: Metric,
    first: str,
    second: str,
    interval: tuple[float, float, float],
    machine_sets: int,
    limit: float,
) -> ToolComparison:
    ratio, lower, upper = interval
    if machine_sets == 1:
        statement = ComparisonStatement.SINGLE_MACHINE_SET
        return ToolComparison(metric_name, first, second, ratio, None, None, statement, limit)
    if math.isinf(limit):
        statement = ComparisonStatement.NOISE_MEASUREMENTS_UNAVAILABLE
        return ToolComparison(metric_name, first, second, None, None, None, statement, limit)
    statement = pick_statement_from_ratio_interval(lower, upper, metric, limit)
    return ToolComparison(metric_name, first, second, ratio, lower, upper, statement, limit)


def keep_measurements_without_failures_for_both_labels(
    measurements: Sequence[Measurement], labels: Collection[str]
) -> list[Measurement]:
    own = [item for item in measurements if item.tool in labels]
    failed = {(item.machine_set, item.input) for item in own if item.failure is not None}
    kept = [item for item in own if (item.machine_set, item.input) not in failed]
    kept_sets, own_sets = ({item.machine_set for item in items} for items in (kept, own))
    return kept if len(kept_sets) >= min(2, len(own_sets)) else []


def compare_measurements(
    metric_name: str,
    metric: Metric,
    first: str,
    second: str,
    measurements: Sequence[Measurement],
    is_complete: bool,
    limit: float,
) -> ToolComparison:
    own = {tool: [item for item in measurements if item.tool == tool] for tool in (first, second)}
    if not is_complete or any(item.failure is not None for items in own.values() for item in items):
        statement = ComparisonStatement.FAILED_MEASUREMENTS
        return ToolComparison(metric_name, first, second, None, None, None, statement, limit)
    first_medians = median_metric_by_machine_set_and_input(own[first], metric_name)
    second_medians = median_metric_by_machine_set_and_input(own[second], metric_name)
    log_ratios = [
        fmean(math.log(value / second_medians[number][key]) for key, value in inputs.items())
        for number, inputs in sorted(first_medians.items())
    ]
    interval = ratio_confidence_interval(log_ratios)
    return build_tool_comparison(metric_name, metric, first, second, interval, len(log_ratios), limit)


def compare_across_runs(
    metric_name: str,
    metric: Metric,
    first: str,
    first_measurements: Sequence[Measurement],
    second: str,
    second_measurements: Sequence[Measurement],
    limit: float,
) -> ToolComparison:
    first_logs, second_logs = (
        [
            fmean(map(math.log, inputs.values()))
            for inputs in median_metric_by_machine_set_and_input(measurements, metric_name).values()
        ]
        for measurements in (first_measurements, second_measurements)
    )
    interval = independent_ratio_confidence_interval(first_logs, second_logs)
    machine_sets = min(len(first_logs), len(second_logs))
    return build_tool_comparison(metric_name, metric, first, second, interval, machine_sets, limit)


def compare_tool_pairs(
    measurements: Sequence[Measurement],
    tools: Sequence[str],
    metrics: Mapping[str, Metric],
    noise_checks: Mapping[str, ToolComparison],
    is_complete: bool,
) -> list[ToolComparison]:
    limits = {name: required_ratio(metric, noise_checks.get(name)) for name, metric in metrics.items()}
    return [
        compare_measurements(name, metrics[name], first, second, measurements, is_complete, limits[name])
        for name in sorted(metrics)
        for first, second in combinations(tools, 2)
    ]
