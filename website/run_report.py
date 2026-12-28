# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

from agent.measure_again import MergedRun, tools_measured_again
from agent.result_folders import LoadedRun, RunDescription
from website.comparison_page_json import SOURCE_LABELS, run_to_page_json
from website.render_pages import copy_page_assets, render_page

RAW_FILES = ("measurements.jsonl", "run.json", "definition.json", "environment.json")
FEATURE_TABLE_KEY = "supported_features"


def repeat_run_command(loaded: LoadedRun) -> str | None:
    run = loaded.description
    if not run.has_full_commit_hash:
        return None
    command = f"nix run github:wavelens/nix-perf/{run.revision}#{run.app} --"
    if run.prior_complete_run:
        folder = f"benchmark/{loaded.benchmark.type}/local-results/{run.prior_complete_run}"
        return f"{command} --update {folder} --tools {' '.join(sorted(tools_measured_again(loaded)))}"
    return f"{command} --size {run.size} --random-value {run.random_value}"


def feature_support_table_rows(run: LoadedRun) -> list[dict[str, Any]]:
    benchmark = run.benchmark
    duplicate = benchmark.duplicate_labels
    own_name_of_duplicate = {duplicate.duplicate: duplicate.tool} if duplicate else {}
    checked = {
        tool: [
            item
            for item in run.measurements
            if item.failure is None and tool in (item.tool, own_name_of_duplicate.get(item.tool))
        ]
        for tool in sorted(benchmark.tools)
    }
    return [
        {
            "label": label,
            "tools": {
                tool: {
                    "measurements": len(results),
                    "successful_measurements": sum(item.feature_errors[name] is None for item in results),
                    "error": next(filter(None, (item.feature_errors[name] for item in results)), None),
                    "partial_reason": next(
                        filter(None, (item.feature_partial_reasons.get(name) for item in results)), None
                    ),
                }
                for tool, results in checked.items()
            },
        }
        for name, label in benchmark.features.items()
    ]


def write_run_html_report(
    run: LoadedRun,
    output: Path,
    site_root: str | None = None,
    type_tools: Collection[str] = (),
    name: str | None = None,
    breadcrumbs: Sequence[tuple[str, str]] = (),
    raw_files_folder: str = "",
    other_runs: Sequence[RunDescription] = (),
    relevance_descriptions: Mapping[str, str] | None = None,
) -> None:
    benchmark = run.benchmark
    relevance_descriptions = relevance_descriptions or {}
    measurements = [measurement for measurement in run.measurements if measurement.tool in benchmark.tools]
    feature_rows = feature_support_table_rows(run)
    if site_root is None:
        copy_page_assets(output.parent)
    output.write_text(
        render_page(
            "run_report.html",
            site_root,
            run=run.description,
            benchmark=benchmark,
            name=name or benchmark.name,
            breadcrumbs=breadcrumbs,
            source_labels=SOURCE_LABELS,
            page_data=run_to_page_json(run, type_tools, relevance_descriptions),
            features_relevance=relevance_descriptions.get(FEATURE_TABLE_KEY),
            feature_rows=feature_rows,
            feature_errors=[
                (row["label"], tool, reason)
                for row in feature_rows
                for tool, result in row["tools"].items()
                if (reason := result["error"] or result["partial_reason"])
            ],
            failures=[measurement for measurement in run.measurements if measurement.failure is not None],
            measurement_count=len(measurements),
            size=benchmark.size_with_name(run.description.size),
            environment=run.environment,
            raw_files=RAW_FILES,
            raw_files_folder=raw_files_folder,
            other_runs=other_runs,
            repeat_command=repeat_run_command(run),
            later_runs_by_tool=run.later_runs_by_tool if isinstance(run, MergedRun) else {},
            test_code_versions=run.test_code_versions() if isinstance(run, MergedRun) else {},
            difference_sentences=run.difference_sentences if isinstance(run, MergedRun) else (),
        )
    )
