# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from agent.measure_again import MergedRun, merge_later_tool_runs
from agent.official_run_rules import check_run_for_official_results
from agent.result_folders import (
    LoadedRun,
    RunSource,
    load_run_folder,
    load_runs_from_local_results,
    load_runs_from_tool_folders,
)
from website.category_overview_page import write_benchmark_type_page
from website.comparison_page_json import SOURCE_LABELS
from website.render_pages import copy_page_assets, render_page
from website.run_report import write_run_html_report

BENCHMARK_TYPE_HEADINGS = {"scheduler": "Scheduler", "cache": "Binary Cache", "evaluator": "Evaluator"}


@dataclass(frozen=True)
class TestDescription:
    name: str
    description: str
    relevance_descriptions: Mapping[str, str] = field(default_factory=dict)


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
    incomplete = sorted(
        load_runs_from_local_results(benchmark_directory),
        key=lambda run: (run.description.source == RunSource.AWS_TRIAL, len(run.measurements), run.description.started),
        reverse=True,
    )
    newest_first = [
        run
        for group in (previews, published)
        for run in sorted(group, key=lambda run: run.description.started, reverse=True)
    ]
    loaded = [*newest_first, *incomplete]
    later_runs: dict[str, list[LoadedRun]] = {}
    for run in loaded:
        if run.description.prior_complete_run:
            later_runs.setdefault(run.description.prior_complete_run, []).append(run)
    complete_runs = [run for run in loaded if not run.description.prior_complete_run]
    missing = later_runs.keys() - {run.description.name for run in complete_runs}
    if missing:
        raise ValueError(f"Other runs update the missing run {', '.join(sorted(missing))}.")
    runs = [merge_later_tool_runs(run, later_runs.get(run.description.name, [])) for run in complete_runs]

    tools = {name: set(benchmark_type.tools) for name, benchmark_type in benchmark_types.items()}
    tests = {(name, test): item for name, kind in benchmark_types.items() for test, item in kind.tests.items()}
    runs_of_tests: dict[tuple[str, str], list[MergedRun]] = {}
    for run in runs:
        benchmark = run.benchmark
        tools.setdefault(benchmark.type, set()).update(benchmark.tools)
        tests.setdefault(
            (benchmark.type, benchmark.test),
            TestDescription(
                benchmark.name,
                benchmark.description,
                {name: metric.relevance_description for name, metric in benchmark.metrics.items()},
            ),
        )
        runs_of_tests.setdefault((benchmark.type, benchmark.test), []).append(run)

    copy_page_assets(output)
    types_on_page: dict[str, list[dict[str, str | None]]] = {}
    for (type_name, test), item in sorted(tests.items()):
        measured = runs_of_tests.get((type_name, test), [])
        own_runs = [
            run for run in loaded if (run.benchmark.type, run.benchmark.test) == (type_name, test)
        ]
        write_test_page(output, type_name, test, item, measured, own_runs, tools[type_name])
        source = measured[0].description.source if measured else None
        types_on_page.setdefault(type_name, []).append({"folder": test, "name": item.name, "source": source})

    for type_name, entries in types_on_page.items():
        write_benchmark_type_page(
            output,
            type_name,
            type_heading(type_name),
            {str(entry["folder"]): str(entry["name"]) for entry in entries},
            {test: item.relevance_descriptions for (name, test), item in tests.items() if name == type_name},
            {test: measured for (name, test), measured in runs_of_tests.items() if name == type_name},
            tools[type_name],
        )

    headings = list(BENCHMARK_TYPE_HEADINGS)
    names = sorted(types_on_page, key=lambda name: headings.index(name) if name in headings else len(headings))
    (output / "index.html").write_text(
        render_page(
            "index.html",
            "",
            types=[{"name": name, "heading": type_heading(name), "tests": types_on_page[name]} for name in names],
            source_labels=SOURCE_LABELS,
        )
    )


def type_heading(name: str) -> str:
    return BENCHMARK_TYPE_HEADINGS.get(name, name.capitalize())


def write_test_page(
    output: Path,
    type_name: str,
    test: str,
    item: TestDescription,
    merged_runs: Sequence[MergedRun],
    runs: Sequence[LoadedRun],
    tools: Collection[str],
) -> None:
    site_root = "../../"
    breadcrumbs = [("All tests", "index.html"), (type_heading(type_name), f"{type_name}/index.html")]
    page = output / type_name / test / "index.html"
    page.parent.mkdir(parents=True)
    if not merged_runs:
        command = f"nix run github:wavelens/nix-perf#{type_name}-all-{test}"
        page.write_text(
            render_page(
                "unmeasured_test.html",
                site_root,
                name=item.name,
                test_description=item.description,
                relevance_descriptions=item.relevance_descriptions,
                command=command,
                breadcrumbs=breadcrumbs,
            )
        )
        return
    shown = merged_runs[0]
    write_run_html_report(
        shown,
        page,
        site_root,
        tools,
        item.name,
        breadcrumbs,
        raw_files_folder=f"{site_root}runs/{shown.description.name}/",
        other_runs=[run.description for run in runs if run.description != shown.description],
        relevance_descriptions=item.relevance_descriptions,
    )
    for run in runs:
        folder = output / "runs" / run.description.name
        if folder.exists():
            raise ValueError(f"Two runs have the name {run.description.name}.")
        run.write(folder)
        write_run_html_report(
            run,
            folder / "index.html",
            site_root,
            tools,
            item.name,
            [*breadcrumbs, (item.name, f"{type_name}/{test}/index.html")],
            relevance_descriptions=item.relevance_descriptions,
        )
