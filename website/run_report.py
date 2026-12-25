# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import re
from collections.abc import Collection
from pathlib import Path

from agent.result_folders import LoadedRun, RunDescription
from website.comparison_page_json import test_to_json_dict
from website.render_pages import copy_page_assets, render_page

RAW_FILES = ("measurements.jsonl", "run.json", "definition.json", "environment.json")


def repeat_run_command(run: RunDescription) -> str | None:
    if not re.fullmatch("[0-9a-f]{40}", run.revision):
        return None
    source = f"github:wavelens/nix-perf/{run.revision}#{run.app}"
    return f"nix run {source} -- --size {run.size} --random-value {run.random_value}"


def write_run_html_report(
    run: LoadedRun, output: Path, site_root: str | None = None, type_tools: Collection[str] = ()
) -> None:
    benchmark = run.benchmark
    test = test_to_json_dict(benchmark.test, benchmark.name, benchmark.description, run, type_tools)
    if site_root is None:
        copy_page_assets(output.parent)
    output.write_text(
        render_page(
            "run_report.html",
            site_root,
            run=run.description,
            benchmark=benchmark,
            page_data={"types": [{"name": benchmark.type, "tools": [], "tests": [test]}]},
            failures=[measurement for measurement in run.measurements if measurement.failure is not None],
            measurement_count=len(run.measurements),
            size=benchmark.size_with_name(run.description.size),
            environment=run.environment,
            raw_files=RAW_FILES,
            repeat_command=repeat_run_command(run.description),
        )
    )
