# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from agent.benchmark_definition import definition_without_tools
from agent.result_folders import (
    LoadedRun,
    RunSource,
    combine_run_results,
    copy_results_to_tool_folders,
    copy_run_to_local_results,
    load_run_folder,
    load_runs_from_tool_folders,
)
from conftest import DEFINITION, MakeRun
from website.build_website import BenchmarkType, build_website, load_benchmark_types
from website.build_website import TestDescription as DescribedTest
from website.category_overview_page import mark_top_two_tools
from website.run_report import write_run_html_report

TYPES = {"scheduler": BenchmarkType(["gradient", "hydra"], {})}
SECONDS = {"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}
TOOLS = {"gradient", "hydra", "nix"}


def tool_changes(*names: str) -> dict[str, Any]:
    return {"tools": {name: {"version": "1.0", "start_program": f"/bin/start-{name}"} for name in names}}


def write_report(run: LoadedRun, folder: Path) -> str:
    write_run_html_report(run, folder / "index.html")
    return (folder / "index.html").read_text()


def page_data(page: Path) -> dict[str, Any]:
    found = re.search(r'id="page-data">(.*?)</script>', page.read_text(), re.DOTALL)
    assert found is not None
    data: dict[str, Any] = json.loads(found[1])
    return data


def report_data(run: LoadedRun, folder: Path) -> dict[str, Any]:
    write_report(run, folder)
    data: dict[str, Any] = page_data(folder / "index.html")["newest"]
    return data


def started_at(run: LoadedRun, started: str) -> LoadedRun:
    return replace(run, description=replace(run.description, started=started))


def single_tool_changes(tool: str, **changes: Any) -> dict[str, Any]:
    return {**tool_changes(tool), "duplicate_tool": tool, **changes}


def linked_pages(page: Path) -> list[Path]:
    links = re.findall(r'<a href="([^"#:]+)"', page.read_text())
    return [(page.parent / link).resolve() for link in links]


def sentences(run: dict[str, Any]) -> list[str]:
    metric = run["metrics"]["seconds"]
    return [item["sentence"] for item in metric["comparisons"]]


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
    assert sentences(data) == ["gradient needs 50% fewer seconds than hydra"]
    page = (tmp_path / "index.html").read_text()
    assert f"{len(shown)} measurements" in page and "gradient-duplicate" not in page
    assert "Incomplete Benchmark" in page and "Stopped early" not in page


def test_report_shows_supported_features(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS, changes={"metrics": {}, "features": {"ifd": "Import from derivation"}})
    errors = {"gradient": None, "gradient-duplicate": None, "hydra": "<b>not</b> allowed"}
    measurements = [replace(item, metrics={}, feature_errors={"ifd": errors[item.tool]}) for item in run.measurements]
    page = write_report(replace(run, measurements=measurements), tmp_path)
    assert page.count(">✓</td>") == 1 and page.count(">✕</td>") == 1
    assert all(tool.version in page for tool in run.benchmark.tools.values())
    assert "Import from derivation, hydra" in page and "&lt;b&gt;not&lt;/b&gt; allowed" in page
    assert "results_graphs.js" not in page


def test_report_shows_partly_supported_features(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS, changes={"metrics": {}, "features": {"ifd": "Import from derivation"}})
    measurements = [
        replace(
            item,
            metrics={},
            feature_errors={"ifd": None},
            feature_partial_reasons={"ifd": "only on the server"} if item.tool == "hydra" else {},
        )
        for item in run.measurements
    ]
    page = write_report(replace(run, measurements=measurements), tmp_path)
    assert page.count('class="partly-supported"') == 1 and page.count('class="supported"') == 1
    assert "only on the server" in page


def test_report_shows_different_feature_results(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS, changes={"metrics": {}, "features": {"ifd": "Import from derivation"}})
    errors = {"gradient": None, "gradient-duplicate": "not allowed", "hydra": None}
    measurements = [replace(item, metrics={}, feature_errors={"ifd": errors[item.tool]}) for item in run.measurements]
    page = write_report(replace(run, measurements=measurements), tmp_path)
    results = [errors[item.tool] for item in run.measurements if item.tool != "hydra"]
    assert page.count(f">{results.count(None)} of {len(results)}</td>") == 1 and page.count(">✓</td>") == 1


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


def test_noisy_report_compares_with_the_noise(tmp_path: Path, make_run: MakeRun) -> None:
    data = report_data(make_run({**SECONDS, "gradient-duplicate": 1.3}), tmp_path)
    metric = data["metrics"]["seconds"]
    assert metric["comparisons"][0]["requiredRatio"] == pytest.approx(1.3, rel=0.01)
    assert "gradient differ by up to 1.3" in metric["repeatToolNoiseCheck"]
    assert "Only larger differences" in metric["repeatToolNoiseCheck"]
    assert "gradient needs 50% fewer seconds than hydra" in sentences(data)


@pytest.mark.parametrize(
    ("tools", "size"), [(("gradient", "hydra"), "single"), (("gradient",), "small")]
)
def test_noise_note_promises_no_comparison_without_one(
    tmp_path: Path, make_run: MakeRun, tools: tuple[str, ...], size: str
) -> None:
    run = make_run({**SECONDS, "gradient-duplicate": 1.3}, size=size, changes=tool_changes(*tools))
    note = report_data(run, tmp_path)["metrics"]["seconds"]["repeatToolNoiseCheck"]
    assert "gradient differ by" in note and "Only larger differences" not in note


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
    shown_files = {official / "index.html", official / "run.json", site / "runs/other/run.json"}
    assert shown_files <= set(linked_pages(page))
    assert page in linked_pages(official / "index.html")
    for path in site.rglob("*.html"):
        assert all(link.is_file() for link in linked_pages(path))


def test_website_shows_newest_local_run(tmp_path: Path, make_run: MakeRun) -> None:
    benchmark = create_tool_folders(tmp_path / "benchmark")
    for name, size, started in (("larger", "small", "2030-01-01T10:20:00Z"), ("newer", "single", "2030-01-02T11:30:00Z")):
        run = make_run(SECONDS, name=name, size=size)
        copy_run_to_local_results(replace(run, description=replace(run.description, started=started)), benchmark)
    build_website(TYPES, benchmark, tmp_path / "site")
    page = (tmp_path / "site/scheduler/chain/index.html").read_text()
    assert "2030-01-01 10:20 UTC, size small" in page and "2030-01-02 11:30 UTC" not in page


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


def test_local_results_accept_runs_of_uncommitted_code(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    folder = copy_run_to_local_results(
        replace(run, description=replace(run.description, revision="unknown")), tmp_path / "benchmark"
    )
    build_website(TYPES, tmp_path / "benchmark", tmp_path / "site")
    assert "was not committed" in (tmp_path / f"site/runs/{folder.name}/index.html").read_text()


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
    header = re.compile(r'<a href="([^"]*)"( aria-current="\w+")?>(?:Scheduler|Binary Cache|Evaluator)</a>')
    assert header.findall(index) == [("scheduler/index.html", ""), ("cache/index.html", "")]
    overview = (tmp_path / "site/cache/index.html").read_text()
    assert header.findall(overview) == [("../scheduler/index.html", ""), ("../cache/index.html", ' aria-current="page"')]
    measured = (tmp_path / "site/scheduler/chain/index.html").read_text()
    assert "<h1>New chain</h1>" in measured and run.benchmark.description in measured and "Changed." not in measured
    assert header.findall(measured)[0] == ("../../scheduler/index.html", ' aria-current="true"')
    missing = (tmp_path / "site/scheduler/wide/index.html").read_text()
    assert "Changed." in missing and "nix run github:wavelens/nix-perf#scheduler-all-wide" in missing


def overview_rows(site: Path) -> list[list[str]]:
    page = (site / "scheduler/index.html").read_text()
    return [re.findall(r"<td class=\"number\">(.*?)</td>", row) for row in page.split("<tr>") if "<td" in row]


HIGHER_IS_BETTER = {"metrics": {"seconds": {"unit": "/s", "better": "higher", "smallest_relevant_difference": 0.05}}}


@pytest.mark.parametrize("size", ["single", "small"])
@pytest.mark.parametrize(
    ("seconds", "options", "expected"),
    [
        ({}, {}, ["<strong>1.00</strong>", "<u>2.00</u>"]),
        ({}, {"changes": HIGHER_IS_BETTER}, ["<u>1.00</u>", "<strong>2.00</strong>"]),
        ({"hydra": 1.04}, {}, ["1.00", "1.04"]),
        ({"gradient-duplicate": 1.3, "hydra": 1.2}, {}, ["1.00", "1.20"]),
        ({"gradient-duplicate": 1.3}, {}, ["<strong>1.00</strong>", "<u>2.00</u>"]),
        ({}, {"failed_tool": "gradient-duplicate"}, ["1.00", "2.00"]),
        ({}, {"failed_tool": "hydra"}, ["1.00", "failed"]),
    ],
)
def test_overview_marks_best_and_second_best_results(
    tmp_path: Path, make_run: MakeRun, size: str, seconds: dict[str, float], options: dict[str, Any], expected: list[str]
) -> None:
    make_run({**SECONDS, **seconds}, size=size, **options).write(tmp_path / "run")
    build_website(TYPES, tmp_path / "none", tmp_path / "site", [tmp_path / "run"])
    rows = [[re.sub(r"1\.00\d", "1.00", cell) for cell in row] for row in overview_rows(tmp_path / "site")]
    assert rows == [expected]


def test_website_rejects_stopped_runs(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    replace(run, description=replace(run.description, finished=None)).write(tmp_path / "run")
    with pytest.raises(ValueError, match="did not finish"):
        build_website(TYPES, tmp_path / "none", tmp_path / "site", [tmp_path / "run"])


def test_overview_marks_agree_with_the_comparison_of_each_input(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    small_inputs = {
        number: min(item.input for item in run.measurements if item.machine_set == number)
        for number in {item.machine_set for item in run.measurements}
    }
    seconds = {"gradient": (1.0, 100.0), "gradient-duplicate": (1.0, 100.0), "hydra": (2.0, 90.0)}
    measurements = [
        replace(item, metrics={"seconds": seconds[item.tool][item.input != small_inputs[item.machine_set]]})
        for item in run.measurements
    ]
    replace(run, measurements=measurements).write(tmp_path / "run")
    build_website(TYPES, tmp_path / "none", tmp_path / "site", [tmp_path / "run"])
    gradient, hydra = overview_rows(tmp_path / "site")[0]
    assert "<strong>" in gradient and "<u>" in hydra


@pytest.mark.parametrize(
    ("better", "close", "expected"),
    [
        (["ab", "ac", "bc"], [], {"a": "best", "b": "second-best"}),
        (["ab", "ac"], ["bc"], {"a": "best", "b": "second-best", "c": "second-best"}),
        (["ac", "bc"], ["ab"], {"a": "best", "b": "best"}),
        (["ab", "ac"], [], {"a": "best"}),
        (["ac", "bc"], [], {}),
        ([], ["ab", "ac", "bc"], {}),
        ([], [], {}),
    ],
)
def test_marks_need_a_clear_order_and_close_tools_share_them(
    better: list[str], close: list[str], expected: dict[str, str]
) -> None:
    pairs = {(pair[0], pair[1]) for pair in [*better, *close, *(pair[::-1] for pair in close)]}
    assert mark_top_two_tools("abc", pairs) == expected


@pytest.mark.parametrize("size", ["single", "small"])
def test_overview_does_not_call_tools_equal_because_of_noise(
    tmp_path: Path, make_run: MakeRun, size: str
) -> None:
    seconds = {**SECONDS, "gradient-duplicate": 1.3, "nix": 2.4}
    make_run(seconds, size=size, changes=tool_changes("gradient", "hydra", "nix")).write(tmp_path / "run")
    types = {"scheduler": BenchmarkType(["gradient", "hydra", "nix"], {})}
    build_website(types, tmp_path / "none", tmp_path / "site", [tmp_path / "run"])
    assert overview_rows(tmp_path / "site") == [["<strong>1.00</strong>", "2.00", "2.40"]]


def test_overview_leaves_unclear_comparisons_unmarked(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    measurements = [
        replace(item, metrics={"seconds": (0.5, 2.0, 4.0)[item.machine_set] if item.tool == "hydra" else 1.0})
        for item in run.measurements
    ]
    replace(run, measurements=measurements).write(tmp_path / "run")
    build_website(TYPES, tmp_path / "none", tmp_path / "site", [tmp_path / "run"])
    assert overview_rows(tmp_path / "site") == [["1.00", "2.00"]]


def test_pages_explain_why_a_value_is_important(tmp_path: Path, make_run: MakeRun) -> None:
    metric = {"unit": "s", "better": "lower", "smallest_relevant_difference": 0.05}
    changes = {"metrics": {"seconds": {**metric, "relevance_description": "Everybody <waits>."}}}
    make_run(SECONDS, changes=changes).write(tmp_path / "explained")
    make_run(SECONDS).write(tmp_path / "older")
    for name, count in (("explained", 1), ("older", 0)):
        site = tmp_path / f"site-{name}"
        build_website(TYPES, tmp_path / "none", site, [tmp_path / name])
        assert (site / "scheduler/index.html").read_text().count("Everybody &lt;waits&gt;.") == count


def test_unmeasured_and_older_results_use_the_current_explanation(tmp_path: Path, make_run: MakeRun) -> None:
    tests = {test: DescribedTest(test, "Builds.", {"seconds": "Everybody waits."}) for test in ("chain", "wide")}
    make_run(SECONDS).write(tmp_path / "run")
    types = {"scheduler": BenchmarkType(["gradient", "hydra"], tests)}
    build_website(types, tmp_path / "none", tmp_path / "site", [tmp_path / "run"])
    for page in ("index.html", "chain/index.html", "wide/index.html"):
        assert "Everybody waits." in (tmp_path / "site/scheduler" / page).read_text()


def test_feature_table_shows_its_explanation(tmp_path: Path, make_run: MakeRun) -> None:
    run = make_run(SECONDS, changes={"metrics": {}, "features": {"ifd": "Import from derivation"}})
    measurements = [replace(item, metrics={}, feature_errors={"ifd": None}) for item in run.measurements]
    replace(run, measurements=measurements).write(tmp_path / "run")
    tests = {"chain": DescribedTest("Chain", "Builds.", {"supported_features": "Flakes need features."})}
    types = {"scheduler": BenchmarkType(["gradient", "hydra"], tests)}
    build_website(types, tmp_path / "none", tmp_path / "site", [tmp_path / "run"])
    for page in ("index.html", "chain/index.html"):
        assert "Flakes need features." in (tmp_path / "site/scheduler" / page).read_text()


@pytest.mark.parametrize("size", ["single", "small"])
@pytest.mark.parametrize(("repeated_seconds", "is_shown"), [(1.04, False), (1.3, True)])
def test_report_mentions_only_relevant_noise(
    tmp_path: Path, make_run: MakeRun, size: str, repeated_seconds: float, is_shown: bool
) -> None:
    data = report_data(make_run({**SECONDS, "gradient-duplicate": repeated_seconds}, size=size), tmp_path)
    assert (data["metrics"]["seconds"]["repeatToolNoiseCheck"] is not None) == is_shown


def test_overview_shows_failed_and_missing_results(tmp_path: Path, make_run: MakeRun) -> None:
    make_run(SECONDS, failed_tool="hydra").write(tmp_path / "run")
    types = {"scheduler": BenchmarkType(["gradient", "hydra", "nix"], {})}
    build_website(types, tmp_path / "none", tmp_path / "site", [tmp_path / "run"])
    assert overview_rows(tmp_path / "site") == [["1.00", "failed", "-"]]


def test_overview_combines_newest_run_of_every_tool(tmp_path: Path, make_run: MakeRun) -> None:
    folders = [tmp_path / name for name in ("newest", "repeated", "other-tool")]
    for number, folder in enumerate(folders):
        run = make_run(SECONDS, name=folder.name)
        if folder.name == "other-tool":
            run = make_run({"nix": 0.5, "nix-duplicate": 0.5}, name=folder.name, changes=single_tool_changes("nix"))
        started_at(run, f"2030-01-0{9 - number}T00:00:00Z").write(folder)
    build_website(TYPES, tmp_path / "none", tmp_path / "site", folders)
    assert overview_rows(tmp_path / "site") == [["<u>1.00</u>", "2.00", "<strong>0.500</strong>"]]
    assert "2030-01-07 to 2030-01-09" in (tmp_path / "site/scheduler/index.html").read_text()
    page = tmp_path / "site/scheduler/chain/index.html"
    linked = linked_pages(page)
    assert all((tmp_path / f"site/runs/{folder.name}/index.html").resolve() in linked for folder in folders)
    assert "nix needs 50% fewer seconds than gradient" in sentences(page_data(page)["newest"])


def test_tool_without_noise_check_leaves_the_marks_of_the_other_tools(tmp_path: Path, make_run: MakeRun) -> None:
    make_run(SECONDS, name="both").write(tmp_path / "both")
    run = make_run(
        {"nix": 0.5, "nix-duplicate": 0.5}, name="nix", changes=single_tool_changes("nix"), failed_tool="nix-duplicate"
    )
    started_at(run, "2030-01-01T00:00:00Z").write(tmp_path / "nix")
    build_website(TYPES, tmp_path / "none", tmp_path / "site", [tmp_path / "both", tmp_path / "nix"])
    data = page_data(tmp_path / "site/scheduler/chain/index.html")["newest"]
    statements = {tuple(item["tools"]): item["statement"] for item in data["metrics"]["seconds"]["comparisons"]}
    assert statements[("gradient", "nix")] == statements[("hydra", "nix")] == "noise_measurements_unavailable"
    assert overview_rows(tmp_path / "site") == [["<strong>1.00</strong>", "<u>2.00</u>", "0.500"]]


@pytest.mark.parametrize(
    ("changes", "facts"),
    [({"result_version": 2}, {}), ({"timeout_seconds": 9}, {"cpu_model": "Other CPU"})],
)
def test_different_test_versions_and_computers_are_not_compared(
    tmp_path: Path, make_run: MakeRun, changes: dict[str, Any], facts: dict[str, Any]
) -> None:
    make_run(SECONDS, name="both").write(tmp_path / "both")
    run = make_run({"nix": 0.5, "nix-duplicate": 0.5}, name="nix", changes=single_tool_changes("nix", **changes))
    changed = replace(run, environment={number: {**own, **facts} for number, own in run.environment.items()})
    started_at(changed, "2030-01-01T00:00:00Z").write(tmp_path / "nix")
    build_website(TYPES, tmp_path / "none", tmp_path / "site", [tmp_path / "both", tmp_path / "nix"])
    data = page_data(tmp_path / "site/scheduler/chain/index.html")["newest"]
    statements = {tuple(item["tools"]): item["statement"] for item in data["metrics"]["seconds"]["comparisons"]}
    assert statements[("gradient", "nix")] == statements[("hydra", "nix")] == "not_comparable"
    assert statements[("gradient", "hydra")] == "better"
    first, second = overview_rows(tmp_path / "site")[0][:2]
    assert first.startswith("<strong>1.00</strong>") and second.startswith("<u>2.00</u>")
    is_older = {tool["name"]: "older version" in tool["warning"] for tool in data["tools"]}
    assert is_older == {"gradient": "result_version" in changes, "hydra": "result_version" in changes, "nix": False}


def official_run_with_newer_local_hydra(folder: Path, make_run: MakeRun) -> Path:
    benchmark = create_tool_folders(folder)
    copy_results_to_tool_folders(make_run(SECONDS, size="full", source=RunSource.AWS_PUBLISHED), benchmark)
    local = make_run({"hydra": 0.5, "hydra-duplicate": 0.5}, name="local", changes=single_tool_changes("hydra"))
    copy_run_to_local_results(started_at(local, "2030-01-01T00:00:00Z"), benchmark)
    return benchmark


def test_published_only_switch_changes_newest_run_of_a_tool(tmp_path: Path, make_run: MakeRun) -> None:
    benchmark = official_run_with_newer_local_hydra(tmp_path / "benchmark", make_run)
    build_website(TYPES, benchmark, tmp_path / "site")
    page = tmp_path / "site/scheduler/chain/index.html"
    data = page_data(page)
    assert [data[key]["metrics"]["seconds"]["tools"]["hydra"]["text"]["median"] for key in ("published", "newest")] == [
        "2.00",
        "0.500",
    ]
    assert [[bool(tool["warning"]) for tool in data[key]["tools"]] for key in ("published", "newest")] == [
        [False, False],
        [False, True],
    ]
    assert 'id="published-only"' in page.read_text()
    overview = (tmp_path / "site/scheduler/index.html").read_text()
    assert overview.count("data-results=") == 2 and "Partly published" in overview
    assert overview.count(">⚠</button>") == 1


def test_switch_is_missing_without_a_difference(tmp_path: Path, make_run: MakeRun) -> None:
    make_run(SECONDS).write(tmp_path / "run")
    build_website(TYPES, tmp_path / "none", tmp_path / "local", [tmp_path / "run"])
    benchmark = create_tool_folders(tmp_path / "benchmark")
    copy_results_to_tool_folders(make_run(SECONDS, size="full", source=RunSource.AWS_PUBLISHED), benchmark)
    build_website(TYPES, benchmark, tmp_path / "official")
    for site in ("local", "official"):
        page = (tmp_path / site / "scheduler/chain/index.html").read_text()
        assert "published-only" not in page and "data-results" not in page
        assert "published-only" not in (tmp_path / site / "scheduler/index.html").read_text()


def test_overview_hides_local_results_of_unpublished_tests(tmp_path: Path, make_run: MakeRun) -> None:
    benchmark = create_tool_folders(tmp_path / "benchmark")
    copy_results_to_tool_folders(make_run(SECONDS, size="full", source=RunSource.AWS_PUBLISHED), benchmark)
    copy_run_to_local_results(make_run(SECONDS, name="other", changes={"test": "other"}), benchmark)
    build_website(TYPES, benchmark, tmp_path / "site")
    overview = (tmp_path / "site/scheduler/index.html").read_text()
    hidden = re.search(r'<tbody data-results="published">(.*?)</tbody>', overview, re.DOTALL)
    assert hidden is not None and "No published results yet" in hidden[1] and "<td" not in hidden[1]


def test_runs_of_different_sizes_are_compared(tmp_path: Path, make_run: MakeRun) -> None:
    sizes = {"full": {"machine_sets": 5, "inputs_per_machine_set": 4, "repetitions": 1}}
    make_run(SECONDS, name="both").write(tmp_path / "both")
    changes = single_tool_changes("nix", sizes=sizes)
    make_run({"nix": 0.5, "nix-duplicate": 0.5}, size="full", name="nix", changes=changes).write(tmp_path / "nix")
    build_website(TYPES, tmp_path / "none", tmp_path / "site", [tmp_path / "both", tmp_path / "nix"])
    data = page_data(tmp_path / "site/scheduler/chain/index.html")["newest"]
    assert "nix needs 50% fewer seconds than gradient" in sentences(data)


def test_new_metric_of_one_tool_keeps_the_other_metrics(tmp_path: Path, make_run: MakeRun) -> None:
    make_run(SECONDS, name="both").write(tmp_path / "both")
    metric = {"unit": "seconds", "better": "lower", "smallest_relevant_difference": 0.05}
    changes = single_tool_changes("hydra", metrics={"other": metric})
    run = make_run({"hydra": 2.0, "hydra-duplicate": 2.0}, name="hydra", changes=changes)
    other = replace(run, measurements=[replace(item, metrics={"other": 7.0}) for item in run.measurements])
    started_at(other, "2030-01-01T00:00:00Z").write(tmp_path / "hydra")
    build_website(TYPES, tmp_path / "none", tmp_path / "site", [tmp_path / "both", tmp_path / "hydra"])
    assert overview_rows(tmp_path / "site") == [["-", "7.00"], ["1.00", "-"]]


def test_outdated_results_are_marked_before_a_new_run(tmp_path: Path, make_run: MakeRun) -> None:
    make_run(SECONDS).write(tmp_path / "run")
    description = DescribedTest("Build chain", "Builds a chain.", result_version=2)
    types = {"scheduler": BenchmarkType(["gradient", "hydra"], {"chain": description})}
    build_website(types, tmp_path / "none", tmp_path / "site", [tmp_path / "run"])
    for page in ("scheduler/index.html", "scheduler/chain/index.html"):
        assert "older version of the test" in (tmp_path / "site" / page).read_text()


def test_official_run_of_one_tool(tmp_path: Path, make_run: MakeRun) -> None:
    seconds = {"hydra": 2.0, "hydra-duplicate": 2.0}
    run = make_run(seconds, size="full", source=RunSource.AWS_PUBLISHED, changes=single_tool_changes("hydra"))
    benchmark = create_tool_folders(tmp_path / "benchmark")
    own = replace(run, description=replace(run.description, app="scheduler-hydra-chain"))
    copy_results_to_tool_folders(own, benchmark)
    build_website(TYPES, benchmark, tmp_path / "site")
    assert overview_rows(tmp_path / "site") == [["-", "2.00"]]


def test_removed_run_fields_are_only_accepted_empty(tmp_path: Path, make_run: MakeRun) -> None:
    make_run(SECONDS).write(tmp_path / "run")
    path = tmp_path / "run/run.json"
    stored = json.loads(path.read_text())
    path.write_text(json.dumps({**stored, "prior_complete_run": None, "rechecked_tool": None}))
    assert load_run_folder(tmp_path / "run").description == make_run(SECONDS).description
    path.write_text(json.dumps({**stored, "prior_complete_run": "other"}))
    with pytest.raises(ValueError, match="prior_complete_run"):
        load_run_folder(tmp_path / "run")


def test_overview_counts_fully_supported_features(tmp_path: Path, make_run: MakeRun) -> None:
    features = {"ifd": "Import from derivation", "recursive": "Recursive Nix"}
    run = make_run(SECONDS, changes={"metrics": {}, "features": features})
    measurements = [
        replace(
            item,
            metrics={},
            feature_errors=dict.fromkeys(features),
            feature_partial_reasons={"ifd": "only on the server"} if item.tool == "hydra" else {},
        )
        for item in run.measurements
    ]
    replace(run, measurements=measurements).write(tmp_path / "run")
    build_website(TYPES, tmp_path / "none", tmp_path / "site", [tmp_path / "run"])
    assert overview_rows(tmp_path / "site") == [["<strong>2</strong>", "<u>1</u>"]]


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
    assert len(pages) == 4
    for page in pages:
        files = re.findall(r'(?:<script src|<link rel="stylesheet" href)="([^"]+)"', page.read_text())
        assert files and all((page.parent / file).is_file() for file in files)
    style = (tmp_path / "site/page_files/style.css").read_text()
    assert re.findall(r"url\(([^)]*)\)|@import", style) == ['"website.woff2"']

def official_run_without_gradient(make_run: MakeRun, **options: Any) -> LoadedRun:
    seconds = {"hydra": 2.0, "hydra-duplicate": 2.0, "nix": 4.0}
    every_tool = json.dumps({**DEFINITION, **tool_changes(*sorted(TOOLS))})
    changes = json.loads(definition_without_tools(every_tool, ["gradient"]))
    run = make_run(seconds, size="full", source=RunSource.AWS_PUBLISHED, name="without-gradient", changes=changes, **options)
    description = replace(run.description, without_tools=("gradient",), started="2030-01-01T00:00:00Z")
    return replace(run, description=description)


def test_official_run_without_a_tool_joins_the_older_run_of_all_tools(tmp_path: Path, make_run: MakeRun) -> None:
    every_tool = {**SECONDS, "nix": 3.0}
    older = make_run(every_tool, size="full", source=RunSource.AWS_PUBLISHED, changes=tool_changes(*sorted(TOOLS)))
    newer = official_run_without_gradient(make_run)
    assert newer.benchmark.duplicate_tool == "hydra" and newer.compare_repeated_tool()["seconds"].first_tool == "hydra"
    assert "gradient" not in {newer.benchmark.tool_name_for_label(item.tool) for item in newer.measurements}
    benchmark = create_tool_folders(tmp_path / "benchmark")
    (benchmark / "scheduler/tools/nix").mkdir()
    copy_results_to_tool_folders(older, benchmark)
    folders = copy_results_to_tool_folders(newer, benchmark)
    assert folders == [benchmark / "scheduler/tools" / tool / "results/without-gradient" for tool in ("hydra", "nix")]
    stored = {folder.parts[-3]: load_run_folder(folder) for folder in folders}
    assert {tool: sorted({item.tool for item in run.measurements}) for tool, run in stored.items()} == {
        "hydra": ["hydra", "hydra-duplicate"],
        "nix": ["nix"],
    }
    assert all(run.description.without_tools == ("gradient",) for run in stored.values())
    assert [path.name for path in (benchmark / "scheduler/tools/gradient/results").iterdir()] == [older.description.name]
    assert sorted(load_runs_from_tool_folders(benchmark), key=lambda run: run.description.started) == [older, newer]

    build_website({"scheduler": BenchmarkType(sorted(TOOLS), {})}, benchmark, tmp_path / "site")
    assert overview_rows(tmp_path / "site") == [["<strong>1.00</strong>", "<u>2.00</u>", "4.00"]]
    page = tmp_path / "site/scheduler/chain/index.html"
    data = page_data(page)["newest"]
    assert [tool["warning"] for tool in data["tools"]] == ["", "", ""]
    assert "Not comparable" not in page.read_text() and "not_comparable" not in page.read_text()
    statements = {tuple(item["tools"]): item["statement"] for item in data["metrics"]["seconds"]["comparisons"]}
    assert statements == {("gradient", "hydra"): "better", ("gradient", "nix"): "better", ("hydra", "nix"): "better"}
    report = (tmp_path / "site/runs/without-gradient/index.html").read_text()
    assert "--size full --without-tool gradient --random-value" in report
    assert "<dt>Left out</dt><dd>gradient</dd>" in report
    assert "Left out" not in (tmp_path / f"site/runs/{older.description.name}/index.html").read_text()


def test_run_without_a_tool_on_other_computers_is_not_comparable(tmp_path: Path, make_run: MakeRun) -> None:
    older = make_run(SECONDS, size="full", source=RunSource.AWS_PUBLISHED)
    newer = official_run_without_gradient(make_run)
    other = {number: {**facts, "cpu_model": "Other CPU"} for number, facts in newer.environment.items()}
    benchmark = create_tool_folders(tmp_path / "benchmark")
    (benchmark / "scheduler/tools/nix").mkdir()
    copy_results_to_tool_folders(older, benchmark)
    copy_results_to_tool_folders(replace(newer, environment=other), benchmark)
    build_website({"scheduler": BenchmarkType(sorted(TOOLS), {})}, benchmark, tmp_path / "site")
    data = page_data(tmp_path / "site/scheduler/chain/index.html")["newest"]
    assert ["Not comparable" in tool["warning"] for tool in data["tools"]] == [True, False, False]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"without_tools": ("gradient", "hydra")}, "left out hydra, but"),
        ({"without_tools": ("gradient",), "app": "scheduler-hydra-chain"}, "all tools"),
    ],
)
def test_website_rejects_wrongly_left_out_tools(
    tmp_path: Path, make_run: MakeRun, changes: dict[str, Any], message: str
) -> None:
    run = official_run_without_gradient(make_run)
    benchmark = create_tool_folders(tmp_path / "benchmark")
    (benchmark / "scheduler/tools/nix").mkdir()
    copy_results_to_tool_folders(replace(run, description=replace(run.description, **changes)), benchmark)
    with pytest.raises(ValueError, match=message):
        build_website({"scheduler": BenchmarkType(sorted(TOOLS), {})}, benchmark, tmp_path / "site")
