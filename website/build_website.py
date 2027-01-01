# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from agent.official_run_rules import check_run_for_official_results
from agent.result_folders import (
    LoadedRun,
    load_run_folder,
    load_runs_from_local_results,
    load_runs_from_tool_folders,
)
from agent.tool_run_comparison import ResultSelections, results_for_run, select_latest_runs
from website.category_overview_page import write_benchmark_type_page
from website.comparison_page_json import PUBLISHED_SOURCE_NAMES, SOURCE_LABELS
from website.render_pages import copy_page_assets, render_page
from website.run_report import write_test_html_report
from website.topic_aggregates import Topic, TopicOfTest, check_topics_of_tests

BENCHMARK_TYPE_HEADINGS = {"scheduler": "Scheduler", "cache": "Binary Cache", "evaluator": "Evaluator"}


@dataclass(frozen=True)
class TestDescription:
    name: str
    description: str
    relevance_descriptions: Mapping[str, str] = field(default_factory=dict)
    result_version: int = 1
    topic: TopicOfTest | None = None


@dataclass(frozen=True)
class BenchmarkType:
    tools: Sequence[str]
    tests: Mapping[str, TestDescription]
    topics: Sequence[Topic] = ()
    topic_baseline_tool: str | None = None

    @property
    def topics_of_tests(self) -> dict[str, TopicOfTest]:
        return {test: item.topic for test, item in self.tests.items() if item.topic is not None}


def load_benchmark_types(path: Path) -> dict[str, BenchmarkType]:
    types = {}
    for name, data in json.loads(path.read_text()).items():
        tests = {
            test: TestDescription(**{**description, "topic": topic and TopicOfTest(**topic)})
            for test, description in data["tests"].items()
            for topic in [description.get("topic")]
        }
        baseline_tool = data.get("topic_baseline_tool")
        if baseline_tool is not None and baseline_tool not in data["tools"]:
            raise ValueError(f"The benchmark type {name} has the baseline tool {baseline_tool}, but no such tool.")
        types[name] = BenchmarkType(
            data["tools"], tests, [Topic(**topic) for topic in data.get("topics", [])], baseline_tool
        )
        check_topics_of_tests(
            types[name].topics,
            types[name].topics_of_tests,
            {test: item.relevance_descriptions for test, item in tests.items()},
        )
    return types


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
        if not run.description.source.is_published or run.description.finished is None:
            raise ValueError(
                f"{run.description.name} is a run of the kind {run.description.source}. "
                f"Only finished runs of the kinds {', '.join(PUBLISHED_SOURCE_NAMES)} belong on the website."
            )
        check_run_for_official_results(run)
    previews = [load_run_folder(folder) for folder in preview_folders]
    for run in previews:
        if run.description.finished is None:
            raise ValueError(f"The run {run.description.name} did not finish.")
    runs = [*published, *previews, *load_runs_from_local_results(benchmark_directory)]

    tools = {name: set(benchmark_type.tools) for name, benchmark_type in benchmark_types.items()}
    tests = {(name, test): item for name, kind in benchmark_types.items() for test, item in kind.tests.items()}
    runs_of_tests: dict[tuple[str, str], list[LoadedRun]] = {}
    for run in sorted(runs, key=lambda run: run.description.started, reverse=True):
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
    selections_of_tests = {
        key: select_latest_runs(own_runs, tests[key].result_version) for key, own_runs in runs_of_tests.items()
    }

    copy_page_assets(output)
    headings = list(BENCHMARK_TYPE_HEADINGS)
    type_names = sorted({name for name, _ in tests})
    names = sorted(type_names, key=lambda name: headings.index(name) if name in headings else len(headings))
    header_links = [(type_heading(name), f"{name}/index.html") for name in names]
    types_on_page: dict[str, list[dict[str, str | None]]] = {}
    for (type_name, test), item in sorted(tests.items()):
        selections = selections_of_tests.get((type_name, test))
        write_test_page(
            output,
            type_name,
            test,
            item,
            selections,
            runs_of_tests.get((type_name, test), []),
            tools[type_name],
            header_links,
        )
        best_known = selections and (selections.published or selections.newest)
        source = best_known.newest_run.description.source if best_known else None
        types_on_page.setdefault(type_name, []).append({"folder": test, "name": item.name, "source": source})

    for type_name, entries in types_on_page.items():
        write_benchmark_type_page(
            output,
            type_name,
            type_heading(type_name),
            {str(entry["folder"]): str(entry["name"]) for entry in entries},
            {test: item.relevance_descriptions for (name, test), item in tests.items() if name == type_name},
            {test: selections for (name, test), selections in selections_of_tests.items() if name == type_name},
            tools[type_name],
            benchmark_types[type_name].topics if type_name in benchmark_types else (),
            benchmark_types[type_name].topics_of_tests if type_name in benchmark_types else {},
            header_links,
            benchmark_types[type_name].topic_baseline_tool if type_name in benchmark_types else None,
        )

    (output / "index.html").write_text(
        render_page(
            "index.html",
            "",
            types=[{"name": name, "heading": type_heading(name), "tests": types_on_page[name]} for name in names],
            source_labels=SOURCE_LABELS,
            header_links=header_links,
        )
    )


def type_heading(name: str) -> str:
    return BENCHMARK_TYPE_HEADINGS.get(name, name.capitalize())


def write_test_page(
    output: Path,
    type_name: str,
    test: str,
    item: TestDescription,
    selections: ResultSelections | None,
    runs: Sequence[LoadedRun],
    tools: Collection[str],
    header_links: Sequence[tuple[str, str]] = (),
) -> None:
    site_root = "../../"
    breadcrumbs = [("All tests", "index.html"), (type_heading(type_name), f"{type_name}/index.html")]
    page = output / type_name / test / "index.html"
    page.parent.mkdir(parents=True)
    if selections is None:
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
                header_links=header_links,
            )
        )
        return
    write_test_html_report(
        selections, page, site_root, tools, item.name, breadcrumbs, runs, item.relevance_descriptions, header_links
    )
    for run in runs:
        folder = output / "runs" / run.description.name
        if folder.exists():
            raise ValueError(f"Two runs have the name {run.description.name}.")
        run.write(folder)
        write_test_html_report(
            ResultSelections(None, results_for_run(run, item.result_version)),
            folder / "index.html",
            site_root,
            tools,
            item.name,
            [*breadcrumbs, (item.name, f"{type_name}/{test}/index.html")],
            relevance_descriptions=item.relevance_descriptions,
            header_links=header_links,
        )
