# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

from agent.result_folders import PUBLISHED_SOURCES, LoadedRun, RunDescription
from agent.tool_run_comparison import ResultSelections, TestToolResults, results_for_run
from website.comparison_page_json import SOURCE_LABELS, results_badge_text, tool_results_to_page_json
from website.render_pages import copy_page_assets, render_page

RAW_FILES = ("measurements.jsonl", "run.json", "definition.json", "environment.json")
FEATURE_TABLE_KEY = "supported_features"


def repeat_run_command(run: RunDescription) -> str | None:
    if not run.has_full_commit_hash:
        return None
    return (
        f"nix run github:wavelens/nix-perf/{run.revision}#{run.app} -- "
        f"--size {run.size} {''.join(f'{option} ' for option in run.repeat_options)}"
        f"--random-value {run.random_value}"
    )


def feature_support_table_rows(results: TestToolResults) -> list[dict[str, Any]]:
    checked = {}
    for tool, run in sorted(results.runs.items()):
        duplicate = run.benchmark.duplicate_labels
        labels = {tool, duplicate.duplicate} if duplicate and duplicate.tool == tool else {tool}
        checked[tool] = [item for item in run.measurements if item.failure is None and item.tool in labels]
    rows = []
    for name, label in results.features.items():
        own = {tool: [item for item in items if name in item.feature_errors] for tool, items in checked.items()}
        rows.append(
            {
                "label": label,
                "tools": {
                    tool: {
                        "measurements": len(items),
                        "successful_measurements": sum(item.feature_errors[name] is None for item in items),
                        "error": next(filter(None, (item.feature_errors[name] for item in items)), None),
                        "partial_reason": next(
                            filter(None, (item.feature_partial_reasons.get(name) for item in items)), None
                        ),
                    }
                    for tool, items in own.items()
                },
            }
        )
    return rows


def list_runs_missing_page_value(
    runs: Sequence[LoadedRun], results: TestToolResults, only_published: bool
) -> list[RunDescription]:
    shown = {run.description.name for run in results.distinct_runs_newest_first}
    return [
        run.description
        for run in sorted(runs, key=lambda run: run.description.started, reverse=True)
        if run.description.name not in shown and (run.description.source.is_published or not only_published)
    ]


def template_values(
    results: TestToolResults, site_root: str | None, other_runs: Sequence[RunDescription]
) -> dict[str, Any]:
    feature_rows = feature_support_table_rows(results)
    warnings = results.warning_reasons()
    runs = []
    for run in results.distinct_runs_newest_first:
        benchmark, tools = run.benchmark, results.tool_names_for_run(run)
        runs.append(
            {
                "description": run.description,
                "benchmark": benchmark,
                "tools": tools,
                "size": benchmark.size_of_run(run.description.size, run.description.test_mode),
                "environment": run.environment,
                "measurement_count": sum(item.tool in tools for item in run.measurements),
                "repeat_command": repeat_run_command(run.description),
                "raw_files_folder": "" if site_root is None else f"{site_root}runs/{run.description.name}/",
                "failures": [
                    item
                    for item in run.measurements
                    if item.failure is not None and benchmark.tool_name_for_label(item.tool) in tools
                ],
            }
        )
    return {
        "runs": runs,
        "badge": results_badge_text(results),
        "tools": [
            {"name": tool, "version": run.benchmark.tools[tool].version, "warning": ". ".join(warnings.get(tool, []))}
            for tool, run in sorted(results.runs.items())
        ],
        "feature_rows": feature_rows,
        "feature_errors": [
            (row["label"], tool, reason)
            for row in feature_rows
            for tool, result in row["tools"].items()
            if (reason := result["error"] or result["partial_reason"])
        ],
        "known_limits": list(dict.fromkeys(limit for run in results.distinct_runs_newest_first for limit in run.benchmark.known_limits)),
        "other_runs": other_runs,
    }


def write_test_html_report(
    selections: ResultSelections,
    output: Path,
    site_root: str | None = None,
    type_tools: Collection[str] = (),
    name: str | None = None,
    breadcrumbs: Sequence[tuple[str, str]] = (),
    all_runs: Sequence[LoadedRun] = (),
    relevance_descriptions: Mapping[str, str] | None = None,
    header_links: Sequence[tuple[str, str]] = (),
) -> None:
    benchmark = selections.newest.newest_run.benchmark
    relevance_descriptions = relevance_descriptions or {}
    choices = selections.page_results_by_published_only_switch(selections.published is not None)
    views = {
        visible_for_switch_position: template_values(
            results,
            site_root,
            list_runs_missing_page_value(all_runs, results, only_published=visible_for_switch_position == "published"),
        )
        for visible_for_switch_position, results in choices.items()
        if results
    }
    if site_root is None:
        copy_page_assets(output.parent)
    output.write_text(
        render_page(
            "run_report.html",
            site_root,
            name=name or benchmark.name,
            description=benchmark.description,
            views=views,
            show_published_only_switch=len(views) > 1,
            has_metrics=bool(benchmark.metrics),
            page_data={
                visible_for_switch_position or "newest": tool_results_to_page_json(results, type_tools, relevance_descriptions)
                for visible_for_switch_position, results in choices.items()
                if results
            },
            breadcrumbs=breadcrumbs,
            header_links=header_links,
            published_labels=[SOURCE_LABELS[source] for source in PUBLISHED_SOURCES],
            source_labels=SOURCE_LABELS,
            features_relevance=relevance_descriptions.get(FEATURE_TABLE_KEY),
            raw_files=RAW_FILES,
        )
    )


def write_run_html_report(run: LoadedRun, output: Path) -> None:
    write_test_html_report(ResultSelections(None, results_for_run(run)), output)
