# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from agent.benchmark_definition import Metric
from agent.comparison import ComparisonStatement
from agent.result_folders import PUBLISHED_SOURCES
from agent.tool_run_comparison import ResultSelections, TestToolResults
from website.comparison_page_json import SOURCE_LABELS, results_badge_text, tool_metric_summary
from website.render_pages import render_page
from website.run_report import FEATURE_TABLE_KEY, feature_support_table_rows
from website.topic_aggregates import Mark, Topic, TopicOfTest, topic_tables
from website.topic_chart import topic_chart_svg


@dataclass(frozen=True)
class ToolCell:
    text: str
    mark: Mark | None


@dataclass(frozen=True)
class MeasuredTableRow:
    label: str
    unit: str
    better: Literal["lower", "higher"]
    relevance: str
    cells: Mapping[str, ToolCell]


@dataclass(frozen=True)
class TestResultBlock:
    name: str
    link: str
    visible_for_switch_position: str | None
    dates: str
    badge: str | None
    all_tools_warning: str
    warnings: Mapping[str, str]
    rows: Sequence[MeasuredTableRow]


def metric_better_and_close_pairs(results: TestToolResults, name: str, metric: Metric) -> set[tuple[str, str]]:
    pairs = set()
    for item in results.comparisons:
        if item.metric != name or math.isinf(item.required_ratio):
            continue
        tools = (item.first_tool, item.second_tool)
        match item.statement:
            case ComparisonStatement.BETTER:
                pairs.add(tools)
            case ComparisonStatement.WORSE:
                pairs.add(tools[::-1])
            case ComparisonStatement.NO_RELEVANT_DIFFERENCE:
                pairs |= {tools, tools[::-1]}
            case ComparisonStatement.SINGLE_MACHINE_SET if item.ratio is not None:
                if max(item.ratio, 1 / item.ratio) > item.required_ratio:
                    pairs.add(tools if (item.ratio < 1) == (metric.better == "lower") else tools[::-1])
                elif item.required_ratio <= metric.smallest_relevant_difference_ratio:
                    pairs |= {tools, tools[::-1]}
    return pairs


def mark_top_two_tools(
    tools: Collection[str], better_and_close_pairs: Collection[tuple[str, str]]
) -> dict[str, Mark]:
    def tools_not_worse_than_others(candidates: Collection[str]) -> list[str]:
        return [
            tool
            for tool in candidates
            if all((tool, other) in better_and_close_pairs for other in candidates if other != tool)
        ]

    best = tools_not_worse_than_others(tools)
    if len(best) == len(tools):
        return {}
    marks: dict[str, Mark] = dict.fromkeys(best, "best")
    if len(best) == 1:
        others = [tool for tool in tools if tool not in best]
        marks |= dict.fromkeys(tools_not_worse_than_others(others), "second-best")
    return marks


def tool_result_text(value: str | None, failed: int, total: int) -> str:
    if value is None:
        return "failed" if failed else "-"
    return f"{value} ({failed} of {total} failed)" if failed else value


def metric_table_row(results: TestToolResults, name: str, metric: Metric, relevance: str) -> MeasuredTableRow:
    summaries = {
        tool: tool_metric_summary(tool, results.tool_metric_values(tool, name) or [], name, metric, is_noisy=False)
        for tool in results.runs
    }
    # A tool without a noise check has no comparison with any tool. The other tools keep their marks.
    comparable = [
        tool
        for tool in results.largest_tool_group
        if summaries[tool]["successful"]
        and not summaries[tool]["failed"]
        and not math.isinf(results.required_ratio(tool, name))
    ]
    marks = mark_top_two_tools(comparable, metric_better_and_close_pairs(results, name, metric))
    cells = {
        tool: ToolCell(
            tool_result_text(
                summary["text"]["median"] if summary["successful"] else None,
                summary["failed"],
                summary["successful"] + summary["failed"],
            ),
            marks.get(tool),
        )
        for tool, summary in summaries.items()
    }
    return MeasuredTableRow(name.replace("_", " "), metric.unit, metric.better, relevance, cells)


def feature_table_row(results: TestToolResults, relevance: str) -> MeasuredTableRow:
    features = feature_support_table_rows(results)
    checked = {
        tool: [row["tools"][tool] for row in features if row["tools"][tool]["measurements"]] for tool in results.runs
    }
    supported = {
        tool: sum(not (result["error"] or result["partial_reason"]) for result in own) for tool, own in checked.items()
    }
    values = {
        tool: None if not own else f"{supported[tool]}{f' of {len(own)}' if len(own) < len(features) else ''}"
        for tool, own in checked.items()
    }
    own = {tool: [item for item in run.measurements if item.tool == tool] for tool, run in results.runs.items()}
    failed = {tool: sum(item.failure is not None for item in items) for tool, items in own.items()}
    comparable = [tool for tool, own_checked in checked.items() if len(own_checked) == len(features) and not failed[tool]]
    marks = mark_top_two_tools(
        comparable,
        [(first, second) for first in comparable for second in comparable if supported[first] >= supported[second]],
    )
    cells = {
        tool: ToolCell(
            tool_result_text(values[tool], failed[tool], len(items)),
            marks.get(tool),
        )
        for tool, items in own.items()
    }
    return MeasuredTableRow("fully supported features", f"of {len(features)}", "higher", relevance, cells)


def measured_test_table_rows(
    results: TestToolResults, relevance_descriptions: Mapping[str, str]
) -> list[MeasuredTableRow]:
    rows = [
        metric_table_row(results, name, metric, relevance_descriptions.get(name, metric.relevance_description))
        for name, metric in sorted(results.metrics.items())
    ]
    if not results.features:
        return rows
    return [feature_table_row(results, relevance_descriptions.get(FEATURE_TABLE_KEY, "")), *rows]


def feature_rows_of_tests(results_of_tests: Sequence[TestToolResults | None]) -> list[tuple[str, dict[str, str]]]:
    """The rows of the feature tables of all tests, with "yes", "partly", "no" or "" (not checked) for each tool.

    A feature that only some measurements of a tool support has their number instead, for example "2 of 3".
    """

    def state(result: Mapping[str, Any]) -> str:
        if not result["measurements"]:
            return ""
        if not result["successful_measurements"]:
            return "no"
        if result["error"]:
            return f"{result['successful_measurements']} of {result['measurements']}"
        return "partly" if result["partial_reason"] else "yes"

    return [
        (row["label"], {tool: state(result) for tool, result in row["tools"].items()})
        for results in results_of_tests
        if results is not None and results.features
        for row in feature_support_table_rows(results)
    ]


def write_benchmark_type_page(
    output: Path,
    type_name: str,
    heading: str,
    test_names: Mapping[str, str],
    relevance_descriptions: Mapping[str, Mapping[str, str]],
    results_of_tests: Mapping[str, ResultSelections],
    tools: Collection[str],
    topics: Sequence[Topic] = (),
    topics_of_tests: Mapping[str, TopicOfTest] | None = None,
    header_links: Sequence[tuple[str, str]] = (),
    topic_baseline_tool: str | None = None,
) -> None:
    has_published = any(selections.published for selections in results_of_tests.values())
    blocks = []
    for test, name in test_names.items():
        if test not in results_of_tests:
            continue
        for position, results in results_of_tests[test].page_results_by_published_only_switch(has_published).items():
            started = [run.description.started[:10] for run in results.distinct_runs_newest_first] if results else []
            warnings = results.warning_reasons() if results else {}
            shared = [
                reason
                for reason in next(iter(warnings.values()), [])
                if results and all(reason in warnings.get(tool, []) for tool in results.runs)
            ]
            blocks.append(
                TestResultBlock(
                    name=name,
                    link=f"{test}/index.html",
                    visible_for_switch_position=position,
                    dates=" to ".join(dict.fromkeys([started[-1], started[0]])) if started else "",
                    badge=results_badge_text(results) if results else None,
                    all_tools_warning=". ".join(shared),
                    warnings={
                        tool: ". ".join(own)
                        for tool, reasons in warnings.items()
                        if (own := [reason for reason in reasons if reason not in shared])
                    },
                    rows=measured_test_table_rows(results, relevance_descriptions[test]) if results else [],
                )
            )
    unmeasured = [
        {"name": name, "link": f"{test}/index.html"}
        for test, name in test_names.items()
        if test not in results_of_tests
    ]
    tables = topic_tables(
        topics, topics_of_tests or {}, test_names, results_of_tests, has_published, tools, topic_baseline_tool
    )
    topic_charts = []
    features = {
        table.visible_for_switch_position: feature_rows_of_tests(
            [
                own.get(table.visible_for_switch_position, own.get(None))
                for test in test_names
                if test in results_of_tests
                for own in [results_of_tests[test].page_results_by_published_only_switch(has_published)]
            ]
        )
        for table in tables
    }
    for table in tables:
        position = table.visible_for_switch_position
        chart = topic_chart_svg(heading, table, sorted(tools), features=features[position])
        if chart:
            file = f"summary-by-topic{'-newest' if table.visible_for_switch_position == 'newest' else ''}.svg"
            (output / type_name / file).write_text(chart)
            topic_charts.append((table.visible_for_switch_position, file))
    # Pages that choose between light and dark themselves, such as the README on GitHub, need one file for each.
    for colors in ("light", "dark") if tables else ():
        position = tables[0].visible_for_switch_position
        chart = topic_chart_svg(heading, tables[0], sorted(tools), colors, features[position])
        if chart:
            (output / type_name / f"summary-by-topic-{colors}.svg").write_text(chart)
    (output / type_name / "index.html").write_text(
        render_page(
            "category_overview.html",
            "../",
            heading=heading,
            header_links=header_links,
            current_page=f"{type_name}/index.html",
            tools=sorted(tools),
            blocks=blocks,
            topic_tables=tables,
            topic_charts=topic_charts,
            show_published_only_switch=any(block.visible_for_switch_position for block in blocks),
            unmeasured=unmeasured,
            published_labels=[SOURCE_LABELS[source] for source in PUBLISHED_SOURCES],
            breadcrumbs=[("All tests", "index.html")],
        )
    )
