# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent.official_run_rules import check_run_for_official_results
from agent.result_folders import (
    LoadedRun,
    RunSource,
    load_run_folder,
    load_runs_from_local_results,
    load_runs_from_tool_folders,
)
from website.comparison_page_json import SOURCE_LABELS, test_to_json_dict
from website.render_pages import copy_page_assets, render_page
from website.run_report import write_run_html_report


@dataclass(frozen=True)
class TestDescription:
    name: str
    description: str


@dataclass(frozen=True)
class BenchmarkType:
    tools: Sequence[str]
    tests: Mapping[str, TestDescription]


def load_benchmark_types(path: Path) -> dict[str, BenchmarkType]:
    return {
        name: BenchmarkType(
            data["tools"], {test: TestDescription(**description) for test, description in data["tests"].items()}
        )
        for name, data in json.loads(path.read_text()).items()
    }


def build_website(
    benchmark_types: Mapping[str, BenchmarkType],
    benchmark_directory: Path,
    output: Path,
    preview_folders: Sequence[Path] = (),
) -> None:
    if output.exists():
        raise ValueError(f"The folder {output} already exists.")
    published = load_runs_from_tool_folders(benchmark_directory)
    for run in published:
        if run.description.source != RunSource.AWS_PUBLISHED or run.description.finished is None:
            raise ValueError(
                f"{run.description.name} is a run of the kind {run.description.source}. "
                f"Only finished runs of the kind {RunSource.AWS_PUBLISHED} belong on the website."
            )
        check_run_for_official_results(run)
    previews = [load_run_folder(folder) for folder in preview_folders]
    runs = [
        run
        for group in (previews, published, load_runs_from_local_results(benchmark_directory))
        for run in sorted(group, key=lambda run: run.description.started, reverse=True)
    ]

    tools = {name: set(benchmark_type.tools) for name, benchmark_type in benchmark_types.items()}
    for run in runs:
        tools.setdefault(run.benchmark.type, set()).update(run.benchmark.tools)
    copy_page_assets(output)
    latest: dict[tuple[str, str], LoadedRun] = {}
    for run in runs:
        folder = output / "runs" / run.description.name
        if folder.exists():
            raise ValueError(f"Two runs have the name {run.description.name}.")
        run.write(folder)
        write_run_html_report(run, folder / "index.html", site_root="../../", type_tools=tools[run.benchmark.type])
        latest.setdefault((run.benchmark.type, run.benchmark.test), run)

    def describe_type(name: str) -> dict[str, Any]:
        measured = {test: run for (type_name, test), run in latest.items() if type_name == name}
        tests = dict(benchmark_types[name].tests) if name in benchmark_types else {}
        for test, run in measured.items():
            tests[test] = TestDescription(run.benchmark.name, run.benchmark.description)
        return {
            "name": name,
            "tools": sorted(tools[name]),
            "tests": [
                test_to_json_dict(test, item.name, item.description, measured.get(test), tools[name], "runs/")
                for test, item in sorted(tests.items())
            ],
        }

    types_on_page = sorted(map(describe_type, tools), key=lambda item: item["name"] not in benchmark_types)
    (output / "index.html").write_text(
        render_page(
            "index.html",
            "",
            page_data={"types": types_on_page},
            runs=runs,
            source_labels=SOURCE_LABELS,
        )
    )
    (output / "benchmark-method.html").write_text(render_page("benchmark-method.html", ""))
