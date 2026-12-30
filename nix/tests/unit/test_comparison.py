# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import math
from dataclasses import replace

import pytest

from agent.benchmark_definition import Metric
from agent.comparison import (
    ComparisonStatement,
    ToolComparison,
    independent_ratio_confidence_interval,
    pick_statement_from_ratio_interval,
    ratio_confidence_interval,
)
from agent.result_folders import LoadedRun
from conftest import MakeRun

LOWER = Metric("seconds", "lower", 0.05)
HIGHER = Metric("builds", "higher", 0.05)


def find_comparison(run: LoadedRun, second: str) -> ToolComparison:
    return next(item for item in run.compare_tools() if item.second_tool == second)


def test_interval_matches_known_values() -> None:
    result = ratio_confidence_interval([math.log(value) for value in (1.18, 1.20, 1.22)])
    assert result == pytest.approx((1.1999, 1.1512, 1.2506), abs=1e-4)


def test_interval_of_independent_runs_matches_known_values() -> None:
    first, second = ([math.log(value) for value in values] for values in ((1.18, 1.20, 1.22), (0.9, 1.0, 1.1, 1.0)))
    assert independent_ratio_confidence_interval(first, second) == pytest.approx((1.2029, 1.0596, 1.3656), abs=1e-4)


def test_independent_runs_need_two_machine_sets_each() -> None:
    assert independent_ratio_confidence_interval([0.0], [0.0, 0.1])[1:] == (0.0, math.inf)


def test_one_machine_set_has_no_finite_interval() -> None:
    assert ratio_confidence_interval([0.0]) == (1.0, 0.0, math.inf)


@pytest.mark.parametrize(
    ("lower", "upper", "metric", "expected"),
    [
        (0.80, 0.90, LOWER, ComparisonStatement.BETTER),
        (1.10, 1.20, LOWER, ComparisonStatement.WORSE),
        (0.80, 0.90, HIGHER, ComparisonStatement.WORSE),
        (1.10, 1.20, HIGHER, ComparisonStatement.BETTER),
        (0.96, 1.04, LOWER, ComparisonStatement.NO_RELEVANT_DIFFERENCE),
        (0.90, 1.00, LOWER, ComparisonStatement.UNCLEAR),
        (1.00, 1.10, LOWER, ComparisonStatement.UNCLEAR),
        (0.50, 2.00, LOWER, ComparisonStatement.UNCLEAR),
    ],
)
def test_statement(lower: float, upper: float, metric: Metric, expected: ComparisonStatement) -> None:
    assert pick_statement_from_ratio_interval(lower, upper, metric, 1.05) == expected


@pytest.mark.parametrize(
    ("lower", "upper", "expected"),
    [
        (0.60, 0.70, ComparisonStatement.BETTER),
        (1.40, 1.50, ComparisonStatement.WORSE),
        (1.20, 1.40, ComparisonStatement.UNCLEAR),
        (0.99, 1.01, ComparisonStatement.UNCLEAR),
    ],
)
def test_statement_with_noise(lower: float, upper: float, expected: ComparisonStatement) -> None:
    assert pick_statement_from_ratio_interval(lower, upper, LOWER, 1.3) == expected


def test_faster_tool_is_better(make_run: MakeRun) -> None:
    result = find_comparison(make_run({"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}), "hydra")
    assert result.statement == ComparisonStatement.BETTER
    assert result.ratio == pytest.approx(0.5)


@pytest.mark.parametrize(
    ("hydra_seconds", "expected"), [(1.2, ComparisonStatement.UNCLEAR), (2.0, ComparisonStatement.BETTER)]
)
def test_only_differences_larger_than_noise_count(
    make_run: MakeRun, hydra_seconds: float, expected: ComparisonStatement
) -> None:
    run = make_run({"gradient": 1.0, "gradient-duplicate": 1.3, "hydra": hydra_seconds})
    result = find_comparison(run, "hydra")
    assert result.statement == expected
    assert result.ratio == pytest.approx(1 / hydra_seconds, rel=0.01)


def test_one_machine_set_is_not_compared(make_run: MakeRun) -> None:
    run = make_run({"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}, size="single")
    assert find_comparison(run, "hydra").statement == ComparisonStatement.SINGLE_MACHINE_SET
    assert find_comparison(run, "hydra").lower is None


def test_failed_measurement_prevents_comparison(make_run: MakeRun) -> None:
    run = make_run({"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}, failed_tool="hydra")
    assert find_comparison(run, "hydra").statement == ComparisonStatement.FAILED_MEASUREMENTS


def test_failed_duplicate_prevents_comparison(make_run: MakeRun) -> None:
    run = make_run({"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}, failed_tool="gradient-duplicate")
    assert find_comparison(run, "hydra").statement == ComparisonStatement.NOISE_MEASUREMENTS_UNAVAILABLE


def test_single_failed_duplicate_keeps_comparison(make_run: MakeRun) -> None:
    run = make_run({"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0})
    failed = next(item for item in run.measurements if item.tool == "gradient-duplicate")
    changed = replace(
        run,
        measurements=[
            replace(item, metrics={}, failure="broken") if item is failed else item for item in run.measurements
        ],
    )
    assert find_comparison(changed, "hydra").statement == ComparisonStatement.BETTER


@pytest.mark.parametrize(
    ("failed_machine_sets", "expected"),
    [({0}, ComparisonStatement.BETTER), ({0, 1}, ComparisonStatement.NOISE_MEASUREMENTS_UNAVAILABLE)],
)
def test_noise_check_needs_two_machine_sets(
    make_run: MakeRun, failed_machine_sets: set[int], expected: ComparisonStatement
) -> None:
    run = make_run({"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0})
    changed = replace(
        run,
        measurements=[
            replace(item, metrics={}, failure="broken")
            if item.tool == "gradient-duplicate" and item.machine_set in failed_machine_sets
            else item
            for item in run.measurements
        ],
    )
    assert find_comparison(changed, "hydra").statement == expected


def test_missing_measurement_prevents_comparison(make_run: MakeRun) -> None:
    run = make_run({"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0})
    hydra = next(item for item in run.measurements if item.tool == "hydra")
    for changed in (
        replace(run, measurements=[item for item in run.measurements if item is not hydra]),
        replace(run, measurements=[item for item in run.measurements if item.repetition == 0]),
        replace(run, measurements=[]),
        replace(run, description=replace(run.description, finished=None)),
    ):
        comparisons = changed.compare_tools()
        assert {item.statement for item in comparisons} == {ComparisonStatement.FAILED_MEASUREMENTS}
