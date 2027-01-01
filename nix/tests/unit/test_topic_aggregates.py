# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
from dataclasses import replace
import re
from pathlib import Path
from typing import Any, Literal

import pytest

from agent.comparison import ComparisonStatement, ToolComparison
from conftest import MakeRun
from website.build_website import BenchmarkType, build_website, load_benchmark_types
from website.build_website import TestDescription as DescribedTest
from website.topic_aggregates import (
    RatioToBest,
    Topic,
    TopicCell,
    TopicOfTest,
    aggregate_topic_ratios,
    compared_test_count_text,
    mark_two_lowest_ratios,
    ratio_to_other_tool,
    topic_cell,
)

SECONDS = {"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}
HIGHER_IS_BETTER = {"metrics": {"seconds": {"unit": "/s", "better": "higher", "smallest_relevant_difference": 0.05}}}
TOPICS = [Topic("speed", "Speed", "How fast builds start."), Topic("memory", "Memory", "How much memory builds need.")]


def described_test(topic: str | None, metric: str = "seconds") -> DescribedTest:
    return DescribedTest("Name", "Text.", {"seconds": "Why."}, topic=topic and TopicOfTest(topic, metric, False))


def topic_rows(
    tmp_path: Path,
    make_run: MakeRun,
    runs: dict[str, dict[str, Any]],
    tests: dict[str, str | None],
    baseline: str | None = None,
) -> dict[str, list[str]]:
    for test, options in runs.items():
        changes = {"test": test, **options.pop("changes", {})}
        make_run({**SECONDS, **options.pop("seconds", {})}, name=test, changes=changes, **options).write(
            tmp_path / test
        )
    types = {
        "scheduler": BenchmarkType(
            ["gradient", "hydra"], {test: described_test(topic) for test, topic in tests.items()}, TOPICS, baseline
        )
    }
    build_website(types, tmp_path / "none", tmp_path / "site", [tmp_path / test for test in runs])
    page = (tmp_path / "site/scheduler/index.html").read_text()
    summary = page.split("<details")[0]
    assert re.findall(r'<th scope="col" class="number">(\w+)</th>', summary) == ["gradient", "hydra"]
    rows = [re.findall(r'<td class="number">(?:<(?:strong|u)>)?([^<]*)', row) for row in summary.split("<tr>")[2:]]
    return dict(zip(["gradient", "hydra"], map(list, zip(*rows, strict=True)), strict=True))


@pytest.mark.parametrize(
    ("tool", "better", "expected"),
    [
        ("hydra", "lower", RatioToBest(4.0, (2.0, 8.0))),
        ("gradient", "lower", RatioToBest(0.25, (0.125, 0.5))),
        ("hydra", "higher", RatioToBest(0.25, (0.125, 0.5))),
        ("gradient", "higher", RatioToBest(4.0, (2.0, 8.0))),
    ],
)
def test_ratio_counts_how_many_times_worse(
    tool: str, better: Literal["lower", "higher"], expected: RatioToBest
) -> None:
    comparison = ToolComparison("seconds", "hydra", "gradient", 4.0, 2.0, 8.0, ComparisonStatement.WORSE, 1.05)
    assert ratio_to_other_tool(comparison, tool, better) == expected


def test_ratio_needs_a_comparison() -> None:
    failed = ToolComparison(
        "seconds", "hydra", "gradient", None, None, None, ComparisonStatement.FAILED_MEASUREMENTS, 1.05
    )
    one_set = ToolComparison(
        "seconds", "hydra", "gradient", 4.0, None, None, ComparisonStatement.SINGLE_MACHINE_SET, 1.05
    )
    assert ratio_to_other_tool(failed, "hydra", "lower") is None
    assert ratio_to_other_tool(one_set, "hydra", "lower") == RatioToBest(4.0, None)


def test_aggregate_is_the_geometric_mean_with_equal_weights() -> None:
    aggregate = aggregate_topic_ratios([RatioToBest(2.0, (1.0, 4.0)), RatioToBest(8.0, (4.0, 16.0))])
    assert aggregate.ratio == pytest.approx(4.0)
    assert aggregate.interval == pytest.approx((2.0, 8.0))
    cell = topic_cell(aggregate)
    assert replace(cell, lowest_and_highest=None) == TopicCell("4.00×", "2.00 to 8.00", ratio=aggregate.ratio)
    assert cell.lowest_and_highest == pytest.approx((2.0, 8.0))


def test_aggregate_without_every_interval_shows_lowest_and_highest_test() -> None:
    aggregate = aggregate_topic_ratios([RatioToBest(2.0, (1.0, 4.0)), RatioToBest(8.0, None)])
    assert aggregate.ratio == pytest.approx(4.0) and aggregate.interval is None
    cell = TopicCell("4.00×", "2.00 to 8.00", None, True, aggregate.ratio, (2.0, 8.0))
    assert topic_cell(aggregate) == cell


def test_missing_test_leaves_no_aggregate() -> None:
    aggregate = aggregate_topic_ratios([RatioToBest(2.0, (1.0, 4.0)), None])
    assert aggregate.ratio is None and aggregate.interval is None
    assert topic_cell(aggregate) == topic_cell(aggregate_topic_ratios([None, RatioToBest(1.0, None)]))
    assert topic_cell(aggregate) == TopicCell("incomplete", "1 of 2 tests")
    assert topic_cell(aggregate_topic_ratios([])).text == "-"


def test_failed_tests_leave_the_number_of_the_other_tests() -> None:
    passed = [RatioToBest(2.0, (1.0, 4.0)), RatioToBest(8.0, (4.0, 16.0))]
    all_passed = topic_cell(aggregate_topic_ratios(passed))
    assert (all_passed.text, all_passed.failure_note) == ("4.00×", "")
    some_failed = aggregate_topic_ratios([*passed, "failed"])
    assert some_failed.ratio == pytest.approx(4.0) and some_failed.interval == pytest.approx((2.0, 8.0))
    cell = topic_cell(some_failed)
    assert (cell.text, cell.note, cell.failure_note) == ("4.00×", "2.00 to 8.00", "failed 1 of 3 tests")
    some_missing = topic_cell(aggregate_topic_ratios([*passed, "failed", None]))
    assert some_missing == TopicCell("incomplete", "2 of 4 tests")
    all_failed = topic_cell(aggregate_topic_ratios(["failed", "failed"]))
    assert all_failed == TopicCell("failed", "", failure_note="failed 2 of 2 tests")


def test_single_test_topic_is_labelled() -> None:
    assert [compared_test_count_text(*counts) for counts in [(0, 2), (1, 1), (1, 3), (2, 3), (3, 3)]] == [
        "no comparison yet",
        "single test",
        "single test, 2 more without comparison",
        "2 of 3 tests",
        "3 tests",
    ]
    aggregate = aggregate_topic_ratios([RatioToBest(2.0, (1.5, 2.5))])
    assert aggregate.ratio == pytest.approx(2.0) and aggregate.interval == pytest.approx((1.5, 2.5))


def test_overview_shows_one_aggregate_per_topic_and_tool(tmp_path: Path, make_run: MakeRun) -> None:
    runs = {"chain": {}, "wide": {"seconds": {"hydra": 8.0}}, "memory": {"changes": HIGHER_IS_BETTER}, "other": {}}
    tests = {"chain": "speed", "wide": "speed", "memory": "memory", "other": None, "unmeasured": "speed"}
    assert topic_rows(tmp_path, make_run, runs, tests) == {"gradient": ["1.00×", "2.00×"], "hydra": ["4.00×", "1.00×"]}
    page = (tmp_path / "site/scheduler/index.html").read_text()
    assert "2 of 3 tests" in page and "single test" in page
    assert '<td class="number"><strong>1.00×</strong></td><td class="number"><u>4.00×</u>' in page
    assert page.count('<details class="panel scroll" id="topic-results-') == 2 and "open_topic_tests.js" in page
    assert '<a class="action" href="summary-by-topic.svg">Show Rendered Image</a>' in page
    chart = (tmp_path / "site/scheduler/summary-by-topic.svg").read_text()
    assert ">Scheduler Benchmark</text>" in chart and "times worse than the best tool" in chart
    assert "Speed: gradient 1.00×, hydra 4.00×." in chart and "Tool versions: gradient 1.0; hydra 1.0" in chart
    # The axis has the lines 1×, 2× and 4× from 112 to 344. A tool with 1 keeps a short mark on its line.
    assert re.findall(r'<path d="M([\d.]+) [\d.]+H([\d.]+)a[^"]*" fill="var\(--tool-(\d)\)"/>', chart) == [
        ("110.5", "112.0", "1"),
        ("112.0", "340.0", "2"),
        ("112.0", "224.0", "1"),
        ("110.5", "112.0", "2"),
    ]
    # The second topic stands next to the first one.
    assert re.findall(r'<g transform="translate\((\d+) 0\)">', chart) == ["16", "444"]
    assert "background" not in chart and "light-dark" not in chart and "prefers-color-scheme:dark" in chart
    light, dark = (
        (tmp_path / f"site/scheduler/summary-by-topic-{colors}.svg").read_text() for colors in ("light", "dark")
    )
    assert "prefers-color-scheme" not in light + dark and light != dark
    assert re.sub(r"<style>.*?</style>", "", light) == re.sub(r"<style>.*?</style>", "", chart)
    assert re.findall(r'href="(wide/index.html)">Name</a><small>seconds, seconds, lower is better', page)


def test_chart_shows_the_features_below_the_topics(tmp_path: Path, make_run: MakeRun) -> None:
    make_run(SECONDS, name="chain", changes={"test": "chain"}).write(tmp_path / "chain")
    features = {"ifd": "Import from derivation", "recursive": "Recursive Nix", "ca": "Content-addressed derivations"}
    run = make_run(SECONDS, name="features", changes={"test": "features", "metrics": {}, "features": features})
    measurements = [
        replace(
            item,
            metrics={},
            feature_errors={**dict.fromkeys(features), **({"recursive": "No."} if item.tool == "hydra" else {})},
            feature_partial_reasons={"ifd": "only on the server"} if item.tool == "hydra" else {},
        )
        for item in run.measurements
    ]
    replace(run, measurements=measurements).write(tmp_path / "features")
    tests = {"chain": described_test("speed"), "features": DescribedTest("Features", "Text.", {})}
    types = {"scheduler": BenchmarkType(["gradient", "hydra"], tests, TOPICS)}
    build_website(types, tmp_path / "none", tmp_path / "site", [tmp_path / "chain", tmp_path / "features"])
    chart = (tmp_path / "site/scheduler/summary-by-topic.svg").read_text()
    rows = re.findall(
        r'<text x="16" y="[\d.]+">([^<]*)</text>((?:<g transform[^>]*><path d="[^"]*" class="[\w-]+"/></g>)+)', chart
    )
    assert [(label, re.findall(r'class="([\w-]+)"', marks)) for label, marks in rows] == [
        ("Import from derivation", ["supported", "partly-supported"]),
        ("Recursive Nix", ["supported", "unsupported"]),
        ("Content-addressed derivations", ["supported", "supported"]),
    ]
    assert (
        "Features: Import from derivation: gradient yes, hydra partly. Recursive Nix: gradient yes, hydra no." in chart
    )
    assert chart.index(">Speed<") < chart.index(">Features<") < chart.rindex("Tool versions:")
    dark = (tmp_path / "site/scheduler/summary-by-topic-dark.svg").read_text()
    assert ">Recursive Nix<" in dark and "--unsupported:#ff8283" in dark and "--unsupported:#c42a2b" in chart


def test_close_numbers_share_the_marks() -> None:
    with_intervals = {
        "gradient": RatioToBest(1.0, (1.0, 1.0)),
        "hydra": RatioToBest(1.05, (0.95, 1.2)),
        "nix": RatioToBest(2.0, (1.8, 2.2)),
        "tribuchet": RatioToBest(2.3, (2.1, 2.5)),
        "attic": RatioToBest(4.0, (3.5, 4.5)),
    }
    assert mark_two_lowest_ratios(with_intervals) == {
        "gradient": "best",
        "hydra": "best",
        "nix": "second-best",
        "tribuchet": "second-best",
    }
    without = {"gradient": 1.0, "hydra": 4.981, "nix": 4.984, "tribuchet": 4.99}
    marks = mark_two_lowest_ratios({tool: RatioToBest(ratio, None) for tool, ratio in without.items()})
    assert marks == {"gradient": "best", "hydra": "second-best", "nix": "second-best"}
    assert mark_two_lowest_ratios({"gradient": RatioToBest(1.0, None), "hydra": RatioToBest(1.001, None)}) == {}
    assert (
        mark_two_lowest_ratios({"gradient": RatioToBest(1.0, (1.0, 1.0)), "hydra": RatioToBest(1.2, (0.9, 1.5))}) == {}
    )
    assert mark_two_lowest_ratios({"gradient": RatioToBest(1.0, None)}) == {}


def test_numbers_compare_with_the_baseline_tool(tmp_path: Path, make_run: MakeRun) -> None:
    runs = {"chain": {}, "wide": {"seconds": {"hydra": 8.0}}, "memory": {"changes": HIGHER_IS_BETTER}}
    tests = {"chain": "speed", "wide": "speed", "memory": "memory"}
    rows = topic_rows(tmp_path, make_run, runs, tests, baseline="hydra")
    assert rows == {"gradient": ["0.250×", "2.00×"], "hydra": ["1.00×", "1.00×"]}
    page = (tmp_path / "site/scheduler/index.html").read_text()
    assert '<td class="number"><strong>0.250×</strong></td><td class="number"><u>1.00×</u></td>' in page
    assert "than hydra, the default tool" in page and "best tool instead" not in page.split("<table>")[1]
    chart = (tmp_path / "site/scheduler/summary-by-topic.svg").read_text()
    # The axis starts at 1/4×, so the line of 1× is in the middle and the bar of a better tool goes to the left.
    assert "times worse than hydra" in chart and ">1/4×<" in chart and ">2×<" in chart
    assert re.findall(r'<path d="M([\d.]+) [\d.]+H([\d.]+)a', chart)[0] == ("266.7", "116.0")
    speed = page.split("<details")[1]
    assert re.findall(r'<td class="number">(?:<\w+>)?([^<]*)', speed) == ["0.500×", "1.00×", "0.125×", "1.00×"]


def test_topic_without_a_number_of_the_baseline_tool_compares_with_the_best_tool(
    tmp_path: Path, make_run: MakeRun
) -> None:
    runs = {"chain": {}, "wide": {}, "far": {"failed_tool": "hydra"}, "memory": {"changes": HIGHER_IS_BETTER}}
    tests = {"chain": "speed", "wide": "speed", "far": "speed", "memory": "memory"}
    rows = topic_rows(tmp_path, make_run, runs, tests, baseline="hydra")
    assert rows == {"gradient": ["1.00×", "2.00×"], "hydra": ["2.00×", "1.00×"]}
    speed, memory = (tmp_path / "site/scheduler/index.html").read_text().split("<table>")[1].split("<tr>")[2:4]
    assert "Compared with the best tool" in speed and "Compared with the best tool" not in memory


def test_baseline_tool_is_checked(tmp_path: Path) -> None:
    types = {"scheduler": {"tools": ["gradient"], "tests": {}, "topic_baseline_tool": "nix"}}
    (tmp_path / "types.json").write_text(json.dumps(types))
    with pytest.raises(ValueError, match="baseline tool nix"):
        load_benchmark_types(tmp_path / "types.json")


@pytest.mark.parametrize("failed_tool", ["hydra", "gradient-duplicate"])
def test_failed_measurement_leaves_the_number_of_the_other_tests(
    tmp_path: Path, make_run: MakeRun, failed_tool: str
) -> None:
    runs = {"chain": {}, "wide": {}, "far": {"failed_tool": failed_tool}}
    rows = topic_rows(tmp_path, make_run, runs, dict.fromkeys(runs, "speed"))
    page = (tmp_path / "site/scheduler/index.html").read_text()
    if failed_tool == "hydra":
        chart = (tmp_path / "site/scheduler/summary-by-topic.svg").read_text()
        assert rows == {"gradient": ["1.00×", "-"], "hydra": ["2.00×", "-"]}
        # The number of hydra comes from two of three tests, so no tool has a mark.
        assert '<td class="number">1.00×</td><td class="number">2.00×<small>failed 1 of 3 tests</small></td>' in page
        assert '>2.00×<tspan class="quiet footer"> failed 1 of 3</tspan></text>' in chart
        assert "hydra 2.00× (failed 1 of 3 tests)" in chart
        # The chart explains no marks and lines. Its only line below the topics has the versions of the tools.
        assert re.findall(r'class="quiet footer">([^<]*)</text>', chart) == ["Tool versions: gradient 1.0; hydra 1.0"]
    else:
        # Without the noise check of the failed duplicate, the website compares no tools of this test.
        assert rows == {"gradient": ["incomplete", "-"], "hydra": ["incomplete", "-"]}
        assert "failed 1 of 3" not in page and not (tmp_path / "site/scheduler/summary-by-topic.svg").exists()
    tests = page.split("<details")[1]
    assert ("failed" in tests) == (failed_tool == "hydra") and ("no comparison" in tests) == (failed_tool != "hydra")


def test_overview_without_topics_has_no_summary(tmp_path: Path, make_run: MakeRun) -> None:
    make_run(SECONDS).write(tmp_path / "run")
    types = {
        "scheduler": {"tools": ["gradient", "hydra"], "tests": {"chain": {"name": "Chain", "description": "Text."}}}
    }
    (tmp_path / "types.json").write_text(json.dumps(types))
    build_website(
        load_benchmark_types(tmp_path / "types.json"), tmp_path / "none", tmp_path / "site", [tmp_path / "run"]
    )
    page = (tmp_path / "site/scheduler/index.html").read_text()
    assert "Summary by topic" not in page and "open_topic_tests.js" not in page


@pytest.mark.parametrize(
    ("topics", "error"),
    [
        (
            {"chain": ("speed", "seconds", False), "wide": ("speed", "seconds", True)},
            "mixes times with and without the evaluation",
        ),
        ({"chain": ("price", "seconds", False)}, "has the topic price"),
        ({"chain": ("speed", "minutes", False)}, "has no metric minutes"),
    ],
)
def test_topics_of_tests_are_checked(tmp_path: Path, topics: dict[str, tuple[str, str, bool]], error: str) -> None:
    tests = {
        test: {
            "name": test,
            "description": "Text.",
            "relevance_descriptions": {"seconds": "Why."},
            "topic": {"id": topic, "metric": metric, "includes_evaluation": includes_evaluation},
        }
        for test, (topic, metric, includes_evaluation) in topics.items()
    }
    types = {
        "scheduler": {
            "tools": ["gradient"],
            "tests": tests,
            "topics": [{"id": "speed", "name": "Speed", "description": "Text."}],
        }
    }
    (tmp_path / "types.json").write_text(json.dumps(types))
    with pytest.raises(ValueError, match=error):
        load_benchmark_types(tmp_path / "types.json")
