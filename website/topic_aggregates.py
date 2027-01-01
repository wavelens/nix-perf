# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from statistics import fmean, geometric_mean
from typing import Literal

from agent.comparison import ToolComparison, median_metric_by_machine_set_and_input
from agent.tool_run_comparison import ResultSelections, TestToolResults
from website.comparison_page_json import format_number

Mark = Literal["best", "second-best"]


@dataclass(frozen=True)
class Topic:
    id: str
    name: str
    description: str


@dataclass(frozen=True)
class TopicOfTest:
    """The topic of one test and the only metric of this test that counts for the topic."""

    id: str
    metric: str
    includes_evaluation: bool


@dataclass(frozen=True)
class RatioToBest:
    """How many times worse a tool is than the best tool or the baseline tool of one test, which has 1.

    A tool that is better than the baseline tool has less than 1.
    """

    ratio: float
    interval: tuple[float, float] | None


@dataclass(frozen=True)
class TopicAggregate:
    ratio: float | None
    interval: tuple[float, float] | None
    lowest_and_highest_test: tuple[float, float] | None
    measured_tests: int
    tests: int
    failed_tests: int = 0


@dataclass(frozen=True)
class TopicCell:
    text: str
    note: str
    mark: Mark | None = None
    note_is_lowest_and_highest_test: bool = False
    ratio: float | None = None
    lowest_and_highest: tuple[float, float] | None = None
    failure_note: str = ""


@dataclass(frozen=True)
class TopicTestRow:
    name: str
    link: str
    metric: str
    unit: str
    cells: Mapping[str, TopicCell]


@dataclass(frozen=True)
class TopicColumn:
    anchor: str
    name: str
    description: str
    test_count: str
    cells: Mapping[str, TopicCell]
    rows: Sequence[TopicTestRow]
    tests_without_comparison: Sequence[tuple[str, str]]
    compared_with_best_tool: bool = True

    @property
    def has_numbers(self) -> bool:
        return any(cell.ratio is not None for cell in self.cells.values())


@dataclass(frozen=True)
class TopicTable:
    visible_for_switch_position: str | None
    topics: Sequence[TopicColumn]
    baseline_tool: str | None = None
    tool_versions: Mapping[str, Sequence[str]] = field(default_factory=dict)


def check_topics_of_tests(
    topics: Collection[Topic],
    topics_of_tests: Mapping[str, TopicOfTest],
    metrics_of_tests: Mapping[str, Collection[str]],
) -> None:
    known = {topic.id for topic in topics}
    includes_evaluation: dict[str, bool] = {}
    for test, own in sorted(topics_of_tests.items()):
        if own.id not in known:
            raise ValueError(
                f"The test {test} has the topic {own.id}, but the known topics are {', '.join(sorted(known))}."
            )
        if own.metric not in metrics_of_tests[test]:
            raise ValueError(f"The test {test} has no metric {own.metric} for its topic {own.id}.")
        if includes_evaluation.setdefault(own.id, own.includes_evaluation) != own.includes_evaluation:
            raise ValueError(
                f"The topic {own.id} mixes times with and without the evaluation. The test {test} differs from the others."
            )


def ratio_to_other_tool(
    comparison: ToolComparison, tool: str, better: Literal["lower", "higher"]
) -> RatioToBest | None:
    """Turns a comparison into "times worse than the other tool", whatever the order and the better direction are."""
    if comparison.ratio is None:
        return None
    is_inverse = (comparison.first_tool == tool) != (better == "lower")
    ratio = 1 / comparison.ratio if is_inverse else comparison.ratio
    lower, upper = comparison.lower, comparison.upper
    if not lower or upper is None or math.isinf(upper):
        return RatioToBest(ratio, None)
    return RatioToBest(ratio, (1 / upper, 1 / lower) if is_inverse else (lower, upper))


def ratios_to_best_tool(
    results: TestToolResults, metric_name: str, baseline_tool: str | None = None
) -> dict[str, RatioToBest] | None:
    """None if the test has no two comparable tools yet. Tools with failed or missing measurements get no ratio.

    With a baseline tool the ratios compare with this tool instead of the best one. They come from the comparison
    of each tool with the baseline tool. No tool gets a ratio if the baseline tool has none.
    """
    metric = results.metrics.get(metric_name)
    if metric is None or len(results.largest_tool_group) < 2:
        return None
    mean_logarithms = {}
    for tool in results.largest_tool_group:
        measurements = results.tool_metric_values(tool, metric_name)
        if measurements and results.runs[tool].is_complete and all(item.failure is None for item in measurements):
            medians = median_metric_by_machine_set_and_input(measurements, metric_name)
            mean_logarithms[tool] = fmean(fmean(map(math.log, inputs.values())) for inputs in medians.values())
    if not mean_logarithms:
        return {}
    if baseline_tool is not None and baseline_tool not in mean_logarithms:
        return {}
    direction = 1 if metric.better == "lower" else -1
    best = baseline_tool or min(sorted(mean_logarithms), key=lambda tool: direction * mean_logarithms[tool])
    ratios = {best: RatioToBest(1.0, (1.0, 1.0))}
    for comparison in results.comparisons:
        tools = {comparison.first_tool, comparison.second_tool}
        if comparison.metric == metric_name and best in tools and tools <= mean_logarithms.keys():
            [tool] = tools - {best}
            ratio = ratio_to_other_tool(comparison, tool, metric.better)
            if ratio is not None:
                ratios[tool] = ratio
    # Without a noise check the website compares no tools, so the best tool gets no ratio either.
    return ratios if len(ratios) > 1 or len(mean_logarithms) == 1 else {}


def aggregate_topic_ratios(test_ratios: Sequence[RatioToBest | Literal["failed"] | None]) -> TopicAggregate:
    """The geometric mean of one ratio per test, each with the same weight.

    "failed" stands for a test with a failed measurement of the tool and None for a test without a ratio for another
    reason. Failed tests don't count for the mean. A test without a ratio for another reason leaves no mean.
    """
    found = [item for item in test_ratios if isinstance(item, RatioToBest)]
    failed = sum(item == "failed" for item in test_ratios)
    if not found or len(found) + failed < len(test_ratios):
        return TopicAggregate(None, None, None, len(found), len(test_ratios), failed)
    ratios = [item.ratio for item in found]
    intervals = [item.interval for item in found if item.interval is not None]
    interval = None
    if len(intervals) == len(found):
        interval = (geometric_mean(lower for lower, _ in intervals), geometric_mean(upper for _, upper in intervals))
    return TopicAggregate(
        geometric_mean(ratios), interval, (min(ratios), max(ratios)), len(found), len(test_ratios), failed
    )


def ratio_text(ratio: float) -> str:
    return f"{format_number(ratio)}×"


def topic_cell(aggregate: TopicAggregate) -> TopicCell:
    failure_note = f"failed {aggregate.failed_tests} of {aggregate.tests} tests" if aggregate.failed_tests else ""
    if aggregate.ratio is None or aggregate.lowest_and_highest_test is None:
        if aggregate.tests == 0:
            return TopicCell("-", "")
        if aggregate.failed_tests == aggregate.tests:
            return TopicCell("failed", "", failure_note=failure_note)
        return TopicCell("incomplete", f"{aggregate.measured_tests} of {aggregate.tests} tests")
    lower, upper = aggregate.interval or aggregate.lowest_and_highest_test
    texts = format_number(lower), format_number(upper)
    if texts[0] == texts[1]:
        return TopicCell(ratio_text(aggregate.ratio), "", ratio=aggregate.ratio, failure_note=failure_note)
    return TopicCell(
        ratio_text(aggregate.ratio),
        f"{texts[0]} to {texts[1]}",
        note_is_lowest_and_highest_test=aggregate.interval is None,
        ratio=aggregate.ratio,
        lowest_and_highest=(lower, upper),
        failure_note=failure_note,
    )


def mark_two_lowest_ratios(ratios: Mapping[str, RatioToBest]) -> dict[str, Mark]:
    """Marks the lowest number and the lowest of the others. A tool shares a mark if its interval reaches the interval
    of the marked number, or if it shows the same number. A number without interval counts as an interval of itself.

    No tool gets a mark if all of them share the first one.
    """

    def tools_close_to_lowest(candidates: Sequence[str]) -> list[str]:
        lowest = min(candidates, key=lambda tool: ratios[tool].ratio)
        upper = (ratios[lowest].interval or (0.0, ratios[lowest].ratio))[1]
        return [
            tool
            for tool in candidates
            if (ratios[tool].interval or (ratios[tool].ratio, 0.0))[0] <= upper
            or ratio_text(ratios[tool].ratio) == ratio_text(ratios[lowest].ratio)
        ]

    tools = sorted(ratios)
    best = tools_close_to_lowest(tools) if tools else []
    if len(best) == len(tools):
        return {}
    others = [tool for tool in tools if tool not in best]
    return {**dict.fromkeys(best, "best"), **dict.fromkeys(tools_close_to_lowest(others), "second-best")}


def compared_test_count_text(compared: int, tests: int) -> str:
    if compared == 0:
        return "no comparison yet"
    if compared == 1:
        return "single test" if tests == 1 else f"single test, {tests - 1} more without comparison"
    return f"{tests} tests" if compared == tests else f"{compared} of {tests} tests"


def has_failed_measurement(results: TestToolResults, tool: str, metric_name: str) -> bool:
    measurements = results.tool_metric_values(tool, metric_name) if tool in results.runs else None
    return any(item.failure is not None for item in measurements or [])


def ratio_cell_text(results: TestToolResults, tool: str, metric_name: str, ratio: RatioToBest | None) -> str:
    if ratio is not None:
        return ratio_text(ratio.ratio)
    if tool not in results.runs:
        return "-"
    return "failed" if has_failed_measurement(results, tool, metric_name) else "no comparison"


def topic_column(
    topic: Topic,
    anchor: str,
    tests: Mapping[str, tuple[str, str, TestToolResults | None]],
    tools: Collection[str],
    baseline_tool: str | None = None,
) -> TopicColumn:
    """tests maps the folder of every test of the topic to its name, its metric and its results.

    The ratios compare with the baseline tool if it has a ratio in every test of the topic, else with the best tool.
    """

    def ratios_of_tests(reference: str | None) -> dict[str, dict[str, RatioToBest]]:
        return {
            test: found
            for test, (_, metric, results) in tests.items()
            if results and (found := ratios_to_best_tool(results, metric, reference)) is not None
        }

    ratios = ratios_of_tests(baseline_tool)
    compared_with_best_tool = baseline_tool is None or not all(baseline_tool in found for found in ratios.values())
    if compared_with_best_tool and baseline_tool is not None:
        ratios = ratios_of_tests(None)
    rows = []
    for test, found in ratios.items():
        name, metric_name, results = tests[test]
        metric = results.metrics[metric_name] if results else None
        if results and metric:
            marks = mark_two_lowest_ratios(found)
            cells = {
                tool: TopicCell(ratio_cell_text(results, tool, metric_name, found.get(tool)), "", marks.get(tool))
                for tool in tools
            }
            unit = f"{metric.unit}, {metric.better} is better"
            rows.append(TopicTestRow(name, f"{test}/index.html", metric_name.replace("_", " "), unit, cells))

    def ratio_or_failure(test: str, tool: str) -> RatioToBest | Literal["failed"] | None:
        _, metric_name, results = tests[test]
        failed = results is not None and has_failed_measurement(results, tool, metric_name)
        return ratios[test].get(tool) or ("failed" if failed else None)

    aggregates = {tool: aggregate_topic_ratios([ratio_or_failure(test, tool) for test in ratios]) for tool in tools}
    # A tool with failed tests has a number of fewer tests than the others, so it gets no mark.
    marks = mark_two_lowest_ratios(
        {
            tool: RatioToBest(aggregate.ratio, aggregate.interval)
            for tool, aggregate in aggregates.items()
            if aggregate.ratio is not None and not aggregate.failed_tests
        }
    )
    return TopicColumn(
        anchor,
        topic.name,
        topic.description,
        compared_test_count_text(len(ratios), len(tests)),
        {tool: replace(topic_cell(aggregate), mark=marks.get(tool)) for tool, aggregate in aggregates.items()},
        rows,
        [(tests[test][0], f"{test}/index.html") for test in tests if test not in ratios],
        compared_with_best_tool,
    )


def topic_tables(
    topics: Sequence[Topic],
    topics_of_tests: Mapping[str, TopicOfTest],
    test_names: Mapping[str, str],
    results_of_tests: Mapping[str, ResultSelections],
    has_published: bool,
    tools: Collection[str],
    baseline_tool: str | None = None,
) -> list[TopicTable]:
    choices = {
        test: selections.page_results_by_published_only_switch(has_published)
        for test, selections in results_of_tests.items()
    }
    has_switch = any(None not in choice for choice in choices.values())
    tables = []
    for position in ("published", "newest") if has_switch else (None,):
        columns = []
        versions: dict[str, set[str]] = {}
        for topic in topics:
            tests = {}
            for test, name in test_names.items():
                if test in topics_of_tests and topics_of_tests[test].id == topic.id:
                    choice = choices.get(test, {})
                    results = choice.get(position, choice.get(None))
                    tests[test] = (name, topics_of_tests[test].metric, results)
                    for tool, run in (results.runs if results else {}).items():
                        versions.setdefault(tool, set()).add(run.benchmark.tools[tool].version)
            anchor = f"topic-{position or 'results'}-{topic.id}"
            columns.append(topic_column(topic, anchor, tests, sorted(tools), baseline_tool))
        if any(column.rows for column in columns):
            tool_versions = {tool: sorted(found) for tool, found in sorted(versions.items())}
            tables.append(TopicTable(position, columns, baseline_tool, tool_versions))
    return tables
