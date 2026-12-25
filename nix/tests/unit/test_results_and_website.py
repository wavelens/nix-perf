# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from agent.result_folders import (
    LoadedRun,
    RunSource,
    combine_run_results,
    copy_results_to_tool_folders,
    copy_run_to_local_results,
    load_run_folder,
    load_runs_from_tool_folders,
)
from conftest import MakeRun
from website.build_website import BenchmarkType, build_website, load_benchmark_types
from website.run_report import write_run_html_report

TYPES = {"scheduler": BenchmarkType(["gradient", "hydra"], {})}
SECONDS = {"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}


def write_report(run: LoadedRun, folder: Path) -> str:
    write_run_html_report(run, folder / "index.html")
    return (folder / "index.html").read_text()


def report_data(run: LoadedRun, folder: Path) -> dict[str, Any]:
    found = re.search(r'id="page-data">(.*?)</script>', write_report(run, folder), re.DOTALL)
    assert found is not None
    data: dict[str, Any] = json.loads(found[1])
    return data


def linked_pages(page: Path) -> list[Path]:
    links = re.findall(r'<a href="([^"#:]+)"', page.read_text())
    return [(page.parent / link).resolve() for link in links]


def sentences(run: dict[str, Any]) -> list[str]:
    metric = run["metrics"]["seconds"]
    return [item["sentence"] for item in (metric["repeatToolNoiseCheck"], *metric["comparisons"])]


def create_tool_folders(folder: Path) -> Path:
    for tool in ("gradient", "hydra"):
        (folder / "scheduler/tools" / tool).mkdir(parents=True)
    return folder


def test_run_folder_keeps_everything(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    run.write(tmp_path / "run")
    assert load_run_folder(tmp_path / "run") == run


def test_combining_restores_split_run(make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    parts = [
        replace(
            run,
            environment={str(number): run.environment[str(number)]},
            measurements=[item for item in run.measurements if item.machine_set == number],
        )
        for number in range(3)
    ]
    assert combine_run_results(parts) == run


def test_combining_rejects_repeated_and_foreign_results(make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    with pytest.raises(ValueError, match="twice"):
        combine_run_results([run, run])
    with pytest.raises(ValueError, match="different runs"):
        combine_run_results([run, replace(run, description=replace(run.description, revision="b" * 40))])


def test_results_survive_the_tool_folders(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    benchmark = create_tool_folders(tmp_path)
    copy_results_to_tool_folders(run, benchmark)
    assert load_runs_from_tool_folders(benchmark) == [run]
    with pytest.raises(ValueError, match="already exists"):
        copy_results_to_tool_folders(run, benchmark)


def test_missing_tool_results_are_rejected(tmp_path: Path, make_run: MakeRun) -> None:
    folders = copy_results_to_tool_folders(make_run(SECONDS), create_tool_folders(tmp_path))
    for path in folders[0].iterdir():
        path.unlink()
    with pytest.raises(ValueError, match="no results for"):
        load_runs_from_tool_folders(tmp_path)


def test_report_shows_limits_and_repeat_command(tmp_path: Path, make_run: MakeRun) -> None:
    page = write_report(make_run(SECONDS), tmp_path)
    assert "Only &lt;one&gt; chain is measured." in page
    app = f"github:wavelens/nix-perf/{'a' * 40}#scheduler-all-chain"
    assert f"nix run {app} -- --size small --random-value {'0' * 64}" in page


def test_report_data_has_every_measurement_and_comparison(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    data = report_data(run, tmp_path)
    tools = data["metrics"]["seconds"]["tools"]
    shown = [item for item in run.measurements if item.tool != "gradient-duplicate"]
    assert sum(len(tool["measurements"]) for tool in tools.values()) == len(shown)
    assert sentences(data) == [
        "Noise check passed: gradient differs from itself by less than 5%.",
        "gradient needs 50% fewer seconds than hydra",
    ]
    page = (tmp_path / "index.html").read_text()
    assert f"{len(shown)} measurements" in page and "gradient-duplicate" not in page
    assert "Incomplete Benchmark" in page and "Stopped early" not in page


def test_report_escapes_failures(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS, failed_tool="hydra")
    page = write_report(run, tmp_path)
    assert "<b>broken</b>" not in page
    assert "&lt;b&gt;broken&lt;/b&gt;" in page
    assert "Missing measurements for gradient and hydra" in sentences(report_data(run, tmp_path))


@pytest.mark.parametrize(
    ("changes", "tool_sentence", "comparison_sentence"),
    [
        ({"failed_tool": "hydra"}, "hydra failed ", "Missing measurements for gradient and hydra"),
        (
            {"failed_tool": "gradient-duplicate"},
            "hydra needs 2.00 seconds",
            "Can't compare gradient and hydra without a noise check",
        ),
        (
            {"size": "single"},
            "hydra needs 2.00 seconds",
            "One machine set is not enough to compare gradient and hydra",
        ),
    ],
)
def test_report_says_why_tools_are_not_compared(
    tmp_path: Path, make_run: MakeRun, changes: dict[str, Any], tool_sentence: str, comparison_sentence: str
) -> None:
    data = report_data(make_run(SECONDS, **changes), tmp_path)
    assert data["metrics"]["seconds"]["tools"]["hydra"]["sentence"].startswith(tool_sentence)
    assert comparison_sentence in sentences(data)


def test_noisy_report_shows_no_tool_ratio(tmp_path: Path, make_run: MakeRun) -> None:
    data = report_data(make_run({**SECONDS, "gradient-duplicate": 1.3}), tmp_path)
    comparisons = data["metrics"]["seconds"]["comparisons"]
    assert [item["ratio"] for item in comparisons] == [None]
    assert data["metrics"]["seconds"]["tools"]["gradient"]["sentence"] == "gradient needs 1.00 seconds"
    assert "Too noisy to compare gradient and hydra" in sentences(data)


def test_report_shows_why_the_noise_check_failed(tmp_path: Path, make_run: MakeRun) -> None:
    page = write_report(make_run(SECONDS, failed_tool="gradient-duplicate"), tmp_path)
    assert "gradient (noise check), input" in page and "broken" in page


def test_report_with_every_measurement_failed(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    failed = [replace(item, metrics={}, failure="measure: broken") for item in run.measurements]
    tools = report_data(replace(run, measurements=failed), tmp_path)["metrics"]["seconds"]["tools"]
    assert {(tool["median"], tool["successful"]) for tool in tools.values()} == {(None, 0)}


def test_report_of_one_tool_and_uncommitted_code(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS, changes={"tools": {"gradient": {"version": "1.0", "start_program": "/bin/start"}}})
    changed = replace(run, description=replace(run.description, revision="abc-dirty"))
    assert "was not committed" in write_report(changed, tmp_path)
    assert report_data(changed, tmp_path)["metrics"]["seconds"]["comparisons"] == []


def test_website_accepts_only_official_runs(tmp_path: Path, make_run: MakeRun) -> None:
    benchmark = create_tool_folders(tmp_path / "benchmark")
    copy_results_to_tool_folders(make_run(SECONDS), benchmark)
    with pytest.raises(ValueError, match="run of the kind local"):
        build_website(TYPES, benchmark, tmp_path / "site")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"revision": "unknown"}, "committed code"),
        ({"size": "small"}, "size full"),
        ({"app": "scheduler-hydra-chain"}, "all tools"),
        ({"commit_time": 1_700_000_000}, "signature of round"),
        ({"random_signature_hex": None}, "0 bytes"),
        ({"random_round": 5}, "random value"),
        ({"random_value": "0" * 64}, "random value"),
    ],
)
def test_website_rejects_faked_descriptions(
    tmp_path: Path, make_run: MakeRun, changes: dict[str, Any], message: str
) -> None:
    run = make_run(SECONDS, size="full", source=RunSource.AWS_PUBLISHED)
    benchmark = create_tool_folders(tmp_path / "benchmark")
    copy_results_to_tool_folders(replace(run, description=replace(run.description, **changes)), benchmark)
    with pytest.raises(ValueError, match=message):
        build_website(TYPES, benchmark, tmp_path / "site")


def test_website_rejects_other_measurements(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS, size="full", source=RunSource.AWS_PUBLISHED)
    shared = {number: {**facts, "separate_cpu_cores": False} for number, facts in run.environment.items()}
    other_input = [replace(run.measurements[0], input="other"), *run.measurements[1:]]
    for number, (changed, message) in enumerate(
        (
            (replace(run, measurements=run.measurements[:-1]), "planned measurements"),
            (replace(run, measurements=other_input), "planned"),
            (replace(run, environment=shared), "shared CPU cores"),
        )
    ):
        benchmark = create_tool_folders(tmp_path / str(number))
        copy_results_to_tool_folders(changed, benchmark)
        with pytest.raises(ValueError, match=message):
            build_website(TYPES, benchmark, tmp_path / "site")


def test_report_of_a_stopped_run(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    stopped = replace(run, description=replace(run.description, finished=None), measurements=run.measurements[:5])
    data = report_data(stopped, tmp_path)
    assert "Stopped early" in (tmp_path / "index.html").read_text()
    assert "Missing measurements for gradient and hydra" in sentences(data)


def test_report_wording_for_higher_is_better(tmp_path: Path, make_run: MakeRun) -> None:
    metric = {"unit": "builds", "better": "higher", "smallest_relevant_difference": 0.05}
    data = report_data(make_run(SECONDS, changes={"metrics": {"seconds": metric}}), tmp_path)
    assert "hydra reaches 100% more builds than gradient" in sentences(data)


def test_website_links_every_run(tmp_path: Path, make_run: MakeRun) -> None:
    benchmark = create_tool_folders(tmp_path / "benchmark")
    copy_results_to_tool_folders(make_run(SECONDS, size="full", source=RunSource.AWS_PUBLISHED), benchmark)
    make_run(SECONDS, name="other").write(tmp_path / "other")
    build_website(TYPES, benchmark, tmp_path / "site", [tmp_path / "other"])
    site = (tmp_path / "site").resolve()
    page = site / "scheduler/chain/index.html"
    assert page in linked_pages(site / "index.html")
    official = site / "runs/2026-12-25-scheduler-chain"
    assert {official / "index.html", official / "run.json", site / "runs/other/run.json"} & set(linked_pages(page)) == {
        official / "index.html",
        site / "runs/other/run.json",
    }
    assert page in linked_pages(official / "index.html")
    for path in site.rglob("*.html"):
        assert all(link.is_file() for link in linked_pages(path))


def test_website_prefers_larger_local_runs(tmp_path: Path, make_run: MakeRun) -> None:
    benchmark = create_tool_folders(tmp_path / "benchmark")
    for name, size, started in (("larger", "small", "2030-01-01T10:20:00Z"), ("newer", "single", "2030-01-02T11:30:00Z")):
        run = make_run(SECONDS, name=name, size=size)
        copy_run_to_local_results(replace(run, description=replace(run.description, started=started)), benchmark)
    build_website(TYPES, benchmark, tmp_path / "site")
    page = (tmp_path / "site/scheduler/chain/index.html").read_text()
    assert "2030-01-02 11:30 UTC, size single" in page and "2030-01-01 10:20 UTC" not in page


def test_website_prefers_official_runs_over_newer_local_ones(tmp_path: Path, make_run: MakeRun) -> None:
    benchmark = create_tool_folders(tmp_path / "benchmark")
    local = make_run(SECONDS, name="local")
    copy_run_to_local_results(replace(local, description=replace(local.description, started="2030-01-01T00:00:00Z")), benchmark)
    build_website(TYPES, benchmark, tmp_path / "site-local")
    copy_results_to_tool_folders(make_run(SECONDS, size="full", source=RunSource.AWS_PUBLISHED), benchmark)
    build_website(TYPES, benchmark, tmp_path / "site-both")
    shown = [
        re.findall(r'<small class="badge[^>]*>([^<]*)<', (tmp_path / site / "index.html").read_text())
        for site in ("site-local", "site-both")
    ]
    assert shown == [["Incomplete Benchmark"], ["Published"]]
    with pytest.raises(ValueError, match="already exists"):
        copy_run_to_local_results(local, benchmark)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"source": RunSource.AWS_PUBLISHED}, "official run"),
        ({"revision": "a" * 40 + "-dirty"}, "uncommitted code"),
        ({"finished": None}, "did not finish"),
    ],
)
def test_local_results_reject_unsuitable_runs(
    tmp_path: Path, make_run: MakeRun, changes: dict[str, Any], message: str
) -> None:
    run = make_run(SECONDS)
    changed = replace(run, description=replace(run.description, **changes))
    with pytest.raises(ValueError, match=message):
        copy_run_to_local_results(changed, tmp_path)
    changed.write(tmp_path / "scheduler/local-results/copied-by-hand")
    with pytest.raises(ValueError, match=message):
        build_website(TYPES, tmp_path, tmp_path / "site")


def test_website_lists_tests_by_category(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    run.write(tmp_path / "run")
    names = {test: {"name": f"New {test}", "description": "Changed."} for test in ("chain", "wide")}
    types = {
        "scheduler": {"tools": ["gradient", "hydra"], "tests": names},
        "cache": {"tools": ["harmonia"], "tests": {"download": {"name": "Download", "description": "Files."}}},
        "evaluator": {"tools": ["nix"], "tests": {}},
    }
    (tmp_path / "types.json").write_text(json.dumps(types))
    loaded = load_benchmark_types(tmp_path / "types.json")
    build_website(loaded, tmp_path / "none", tmp_path / "site", [tmp_path / "run"])
    index = (tmp_path / "site/index.html").read_text()
    entries = re.findall(r'<h2>(.*?)</h2>|<li><a href="(.*?)">(.*)', index)
    assert ["".join(entry) for entry in entries] == [
        "Scheduler",
        "scheduler/chain/index.htmlNew chain",
        "scheduler/wide/index.htmlNew wide",
        "Binary Cache",
        "cache/download/index.htmlDownload",
    ]
    assert index.count("No results yet") == 2
    measured = (tmp_path / "site/scheduler/chain/index.html").read_text()
    assert "<h1>New chain</h1>" in measured and run.benchmark.description in measured and "Changed." not in measured
    missing = (tmp_path / "site/scheduler/wide/index.html").read_text()
    assert "Changed." in missing and "nix run github:wavelens/nix-perf#scheduler-all-wide" in missing


def test_website_is_not_built_into_an_existing_folder(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="already exists"):
        build_website({}, tmp_path, tmp_path)


def test_empty_website_says_so(tmp_path: Path) -> None:
    (tmp_path / "benchmark").mkdir()
    build_website({}, tmp_path / "benchmark", tmp_path / "site")
    assert "No tests yet" in (tmp_path / "site/index.html").read_text()


def test_pages_load_only_their_own_files(tmp_path: Path, make_run: MakeRun) -> None:
    make_run(SECONDS).write(tmp_path / "run")
    benchmark = create_tool_folders(tmp_path / "benchmark")
    build_website(TYPES, benchmark, tmp_path / "site", [tmp_path / "run"])
    pages = list((tmp_path / "site").rglob("*.html"))
    assert len(pages) == 3
    for page in pages:
        files = re.findall(r'(?:<script src|<link rel="stylesheet" href)="([^"]+)"', page.read_text())
        assert files and all((page.parent / file).is_file() for file in files)
    style = (tmp_path / "site/page_files/style.css").read_text()
    assert re.findall(r"url\(([^)]*)\)|@import", style) == ['"website.woff2"']