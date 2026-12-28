# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from agent.benchmark_definition import Metric
from agent.comparison import ComparisonStatement
from agent.measure_again import MergedRun
from agent.result_folders import LoadedRun
from website.comparison_page_json import SOURCE_LABELS, tool_metric_summary
from website.render_pages import render_page
from website.run_report import FEATURE_TABLE_KEY, feature_support_table_rows

Mark = Literal["best", "second-best"]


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


def metric_better_and_close_pairs(run: LoadedRun, name: str, metric: Metric) -> set[tuple[str, str]]:
    noise = run.compare_repeated_tool().get(name)
    if noise is None or noise.ratio is None:
        return set()
    threshold = max(1 + metric.smallest_relevant_difference, noise.ratio, 1 / noise.ratio)
    pairs = set()
    for item in run.compare_tools():
        if item.metric != name:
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
                if max(item.ratio, 1 / item.ratio) <= threshold:
                    pairs |= {tools, tools[::-1]}
                else:
                    pairs.add(tools if (item.ratio < 1) == (metric.better == "lower") else tools[::-1])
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


def metric_table_row(run: LoadedRun, name: str, metric: Metric, relevance: str) -> MeasuredTableRow:
    failed = {measurement.tool for measurement in run.measurements if measurement.failure is not None}
    marks = mark_top_two_tools(run.benchmark.tools.keys() - failed, metric_better_and_close_pairs(run, name, metric))
    cells = {}
    for tool in run.benchmark.tools:
        own = [measurement for measurement in run.measurements if measurement.tool == tool]
        summary = tool_metric_summary(tool, own, name, metric, is_noisy=False)
        value = None if summary["median"] is None else summary["text"]["median"]
        cells[tool] = ToolCell(tool_result_text(value, summary["failed"], len(own)), marks.get(tool))
    return MeasuredTableRow(name.replace("_", " "), metric.unit, metric.better, relevance, cells)


def feature_table_row(run: LoadedRun, relevance: str) -> MeasuredTableRow:
    features = feature_support_table_rows(run)
    supported = {
        tool: sum(
            not (result["error"] or result["partial_reason"])
            for result in (row["tools"][tool] for row in features)
        )
        for tool in run.benchmark.tools
        if all(row["tools"][tool]["measurements"] for row in features)
    }
    own = {tool: [item for item in run.measurements if item.tool == tool] for tool in run.benchmark.tools}
    failed = {tool: sum(item.failure is not None for item in items) for tool, items in own.items()}
    comparable = [tool for tool in supported if not failed[tool]] if run.description.finished else []
    marks = mark_top_two_tools(
        comparable,
        [(first, second) for first in comparable for second in comparable if supported[first] >= supported[second]],
    )
    cells = {
        tool: ToolCell(
            tool_result_text(str(supported[tool]) if tool in supported else None, failed[tool], len(items)),
            marks.get(tool),
        )
        for tool, items in own.items()
    }
    return MeasuredTableRow("fully supported features", f"of {len(features)}", "higher", relevance, cells)


def measured_test_table_rows(run: LoadedRun, relevance_descriptions: Mapping[str, str]) -> list[MeasuredTableRow]:
    benchmark = run.benchmark
    rows = [
        metric_table_row(run, name, metric, relevance_descriptions.get(name, metric.relevance_description))
        for name, metric in sorted(benchmark.metrics.items())
    ]
    if not benchmark.features:
        return rows
    return [feature_table_row(run, relevance_descriptions.get(FEATURE_TABLE_KEY, "")), *rows]


def runs_with_new_tools(runs: Sequence[MergedRun]) -> list[MergedRun]:
    chosen: list[MergedRun] = []
    shown: set[str] = set()
    for run in runs:
        measured = {item.tool for item in run.measurements if item.failure is None} & set(run.benchmark.tools)
        if not chosen or measured - shown:
            chosen.append(run)
            shown |= measured
    return chosen


def write_benchmark_type_page(
    output: Path,
    type_name: str,
    heading: str,
    test_names: Mapping[str, str],
    relevance_descriptions: Mapping[str, Mapping[str, str]],
    runs_of_tests: Mapping[str, Sequence[MergedRun]],
    tools: Collection[str],
) -> None:
    measured = [
        {
            "name": name,
            "link": f"{test}/index.html" if number == 0 else f"../runs/{run.description.name}/index.html",
            "run": run.description,
            "later_runs_by_tool": run.later_runs_by_tool,
            "test_code_versions": run.test_code_versions(),
            "rows": measured_test_table_rows(run, relevance_descriptions[test]),
        }
        for test, name in test_names.items()
        for number, run in enumerate(runs_with_new_tools(runs_of_tests.get(test, [])))
    ]
    unmeasured = [
        {"name": name, "link": f"{test}/index.html"} for test, name in test_names.items() if not runs_of_tests.get(test)
    ]
    (output / type_name / "index.html").write_text(
        render_page(
            "category_overview.html",
            "../",
            heading=heading,
            tools=sorted(tools),
            measured=measured,
            unmeasured=unmeasured,
            source_labels=SOURCE_LABELS,
            breadcrumbs=[("All tests", "index.html")],
        )
    )
