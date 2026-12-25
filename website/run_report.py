# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from collections.abc import Collection, Sequence
from pathlib import Path

from agent.result_folders import LoadedRun, RunDescription
from website.comparison_page_json import SOURCE_LABELS, run_to_page_json
from website.render_pages import copy_page_assets, render_page

RAW_FILES = ("measurements.jsonl", "run.json", "definition.json", "environment.json")


def repeat_run_command(run: RunDescription) -> str | None:
    if not run.has_full_commit_hash:
        return None
    source = f"github:wavelens/nix-perf/{run.revision}#{run.app}"
    return f"nix run {source} -- --size {run.size} --random-value {run.random_value}"


def write_run_html_report(
    run: LoadedRun,
    output: Path,
    site_root: str | None = None,
    type_tools: Collection[str] = (),
    name: str | None = None,
    breadcrumbs: Sequence[tuple[str, str]] = (),
    raw_files_folder: str = "",
    other_runs: Sequence[RunDescription] = (),
) -> None:
    benchmark = run.benchmark
    measurements = [measurement for measurement in run.measurements if measurement.tool in benchmark.tools]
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
            page_data=run_to_page_json(run, type_tools),
            failures=[measurement for measurement in run.measurements if measurement.failure is not None],
            measurement_count=len(measurements),
            size=benchmark.size_with_name(run.description.size),
            environment=run.environment,
            raw_files=RAW_FILES,
            raw_files_folder=raw_files_folder,
            other_runs=other_runs,
            repeat_command=repeat_run_command(run.description),
        )
    )
