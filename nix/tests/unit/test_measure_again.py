# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
import re
from collections.abc import Collection, Mapping
from dataclasses import replace
from pathlib import Path
from statistics import median
from typing import Any

import pytest

from agent.comparison import ComparisonStatement
from agent.measure_again import MergedRun, load_merged_run, make_rerun_benchmark, merge_later_tool_runs
from agent.measurements import Measurement
from agent.result_folders import LoadedRun, RunSource, copy_run_to_local_results
from conftest import DEFINITION, FACTS, MakeRun
from website.build_website import build_website

SECONDS = {"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}


def start_program(tool: str, version: str) -> str:
    return f"/bin/start-{tool}" if version == "1.0" else f"/bin/start-{tool}-{version}"


def newer_tools(versions: Mapping[str, str]) -> dict[str, dict[str, str]]:
    return {name: {"version": version, "start_program": start_program(name, version)} for name, version in versions.items()}


def newer_definition(versions: Mapping[str, str]) -> str:
    return json.dumps({**DEFINITION, "tools": newer_tools(versions)})


def measure_again(
    make_run: MakeRun,
    earlier: LoadedRun,
    versions: Mapping[str, str],
    seconds: Mapping[str, float],
    tools: Collection[str] | None = None,
    name: str = "later",
    started: str = "2026-12-26T01:00:00Z",
    **options: Any,
) -> LoadedRun:
    definition, rechecked = make_rerun_benchmark(newer_definition(versions), merge_later_tool_runs(earlier, []), tools)
    run = make_run(seconds, name=name, changes=json.loads(definition), **options)
    prior = earlier.description.name
    return replace(
        run, description=replace(run.description, started=started, prior_complete_run=prior, rechecked_tool=rechecked)
    )


def seconds_of(run: LoadedRun, tool: str) -> float:
    return median(item.metrics["seconds"] for item in run.measurements if item.tool == tool)


def statements(run: LoadedRun) -> dict[tuple[str, str], ComparisonStatement]:
    return {(item.first_tool, item.second_tool): item.statement for item in run.compare_tools()}


def test_new_tool_joins_the_earlier_run(make_run: MakeRun) -> None:
    earlier = make_run(SECONDS)
    later = measure_again(make_run, earlier, {"gradient": "1.0", "hydra": "1.0", "nix": "3"}, {"gradient": 1.01, "nix": 4.0})
    assert later.description.rechecked_tool == "gradient"
    assert later.benchmark.tool_labels == ["gradient", "nix"]
    merged = merge_later_tool_runs(earlier, [later])
    assert [seconds_of(merged, tool) for tool in ("gradient", "hydra", "nix")] == pytest.approx([1.0, 2.0, 4.0], rel=0.01)
    assert merged.benchmark.tools["nix"].version == "3"
    assert merged.later_runs_by_tool == {"nix": later.description}
    assert statements(merged)["hydra", "nix"] == ComparisonStatement.BETTER


def test_newest_values_replace_older_ones(make_run: MakeRun) -> None:
    earlier = make_run(SECONDS)
    versions = {"gradient": "2.0", "hydra": "1.0"}
    first = measure_again(make_run, earlier, versions, {"hydra": 2.0, "gradient": 5.0})
    second = measure_again(
        make_run, earlier, versions, {"hydra": 2.0, "gradient": 6.0}, name="last", started="2026-12-27T01:00:00Z"
    )
    merged = merge_later_tool_runs(earlier, [second, first])
    assert {item.tool for item in merged.measurements} == {"gradient", "hydra"}
    assert len([item for item in merged.measurements if item.tool == "gradient"]) == 12
    assert seconds_of(merged, "gradient") == pytest.approx(6.0, rel=0.01)
    assert merged.benchmark.tools["gradient"].version == "2.0"


def test_changed_computer_speed_hides_smaller_differences(make_run: MakeRun) -> None:
    earlier = make_run(SECONDS)
    versions = {"gradient": "1.0", "hydra": "1.0", "nix": "3"}
    slower = measure_again(make_run, earlier, versions, {"gradient": 1.3, "nix": 2.4})
    calm = measure_again(
        make_run, earlier, versions, {"gradient": 1.0, "nix": 2.4}, ["nix"], name="last", started="2026-12-27T01:00:00Z"
    )
    merged = merge_later_tool_runs(earlier, [slower, calm])
    assert statements(merged) == {
        ("gradient", "hydra"): ComparisonStatement.BETTER,
        ("gradient", "nix"): ComparisonStatement.BETTER,
        ("hydra", "nix"): ComparisonStatement.UNCLEAR,
    }
    assert merged.compare_repeated_tool()["seconds"].ratio == pytest.approx(1 / 1.3)


@pytest.mark.parametrize(
    ("changes", "facts", "random_value", "message"),
    [
        ({"tools": newer_tools({"gradient": "1.1", "hydra": "2.0"})}, FACTS, None, "The test changed"),
        ({"possible_inputs": [f"other-{number}" for number in range(8)]}, FACTS, None, "The test changed"),
        ({"machines": {}}, FACTS, None, "The test changed"),
        ({"timeout_seconds": 6}, FACTS, None, "The test changed"),
        (
            {"metrics": {"seconds": {**DEFINITION["metrics"]["seconds"], "smallest_relevant_difference": 0.5}}},
            FACTS,
            None,
            "The test changed",
        ),
        ({}, {**FACTS, "memory_gib": 32}, None, "different computer"),
        ({}, FACTS, "1" * 64, "different random values"),
    ],
)
def test_other_test_or_computer_is_rejected(
    make_run: MakeRun, changes: dict[str, Any], facts: dict[str, Any], random_value: str | None, message: str
) -> None:
    earlier = make_run(SECONDS)
    later = measure_again(make_run, earlier, {"gradient": "1.0", "hydra": "2.0"}, {"gradient": 1.0, "hydra": 2.0})
    changed = replace(
        later,
        description=replace(later.description, random_value=random_value or later.description.random_value),
        definition=json.dumps({**json.loads(later.definition), **changes}),
        environment=dict.fromkeys(later.environment, facts),
    )
    with pytest.raises(ValueError, match=message):
        merge_later_tool_runs(earlier, [changed])


def test_published_run_is_not_updated(make_run: MakeRun) -> None:
    earlier = make_run(SECONDS)
    later = measure_again(make_run, earlier, {"gradient": "1.0", "hydra": "2.0"}, {"gradient": 1.0, "hydra": 0.5})
    published = replace(earlier, description=replace(earlier.description, source=RunSource.AWS_PUBLISHED))
    with pytest.raises(ValueError, match="made on AWS"):
        merge_later_tool_runs(published, [later])


def test_rechecked_tool_must_match_its_newest_values(make_run: MakeRun) -> None:
    earlier = make_run(SECONDS)
    first = measure_again(make_run, earlier, {"gradient": "1.0", "hydra": "2.0"}, {"gradient": 1.0, "hydra": 3.0})
    second = measure_again(
        make_run, earlier, {"gradient": "2.0", "hydra": "1.0"}, {"gradient": 5.0, "hydra": 2.0}, name="last", started="2026-12-27T01:00:00Z"
    )
    with pytest.raises(ValueError, match="The test changed"):
        merge_later_tool_runs(earlier, [first, second])


@pytest.mark.parametrize(
    ("versions", "tools", "failed_tool", "message"),
    [
        ({"gradient": "1.0", "hydra": "1.0"}, None, None, "No tool changed"),
        ({"hydra": "2.0"}, None, None, "Use scheduler-all-chain"),
        ({"gradient": "1.0", "hydra": "1.0"}, ["missing"], None, "Unknown tools: missing"),
        ({"gradient": "2.0", "hydra": "2.0"}, None, None, "changed or failed"),
        ({"gradient": "2.0", "hydra": "1.0"}, None, "hydra", "changed or failed"),
    ],
)
def test_unsuitable_tool_choice_is_rejected(
    make_run: MakeRun, versions: dict[str, str], tools: list[str] | None, failed_tool: str | None, message: str
) -> None:
    earlier: MergedRun = merge_later_tool_runs(make_run(SECONDS, failed_tool=failed_tool), [])
    with pytest.raises(ValueError, match=message):
        make_rerun_benchmark(newer_definition(versions), earlier, tools)


def test_stopped_runs_are_not_updated(make_run: MakeRun) -> None:
    run = make_run(SECONDS)
    stopped = merge_later_tool_runs(replace(run, description=replace(run.description, finished=None)), [])
    with pytest.raises(ValueError, match="stopped before it finished"):
        make_rerun_benchmark(newer_definition({"gradient": "1.0", "hydra": "2.0"}), stopped, None)


def test_feature_tests_also_measure_an_unchanged_tool(make_run: MakeRun) -> None:
    changes = {"metrics": {}, "features": {"flakes": "Flakes"}}
    earlier = merge_later_tool_runs(make_run(SECONDS, changes=changes), [])
    definition = json.dumps({**json.loads(newer_definition({"gradient": "1.0", "hydra": "2.0"})), **changes})
    data, rechecked = make_rerun_benchmark(definition, earlier, ["hydra"])
    assert rechecked == "gradient" and set(json.loads(data)["tools"]) == {"gradient", "hydra"}


def test_other_feature_results_of_the_rechecked_tool_are_reported(make_run: MakeRun) -> None:
    changes = {"features": {"flakes": "Flakes"}}

    def with_features(run: LoadedRun, errors: Mapping[str, str | None]) -> LoadedRun:
        measurements = [replace(item, feature_errors={"flakes": errors.get(item.tool)}) for item in run.measurements]
        return replace(run, measurements=measurements, definition=json.dumps({**json.loads(run.definition), **changes}))

    first, error = make_run(SECONDS), "error: flakes are disabled"
    later = measure_again(make_run, first, {"gradient": "1.0", "hydra": "2.0"}, {"gradient": 1.0, "hydra": 3.0})
    failing = with_features(later, {"gradient": error})
    merged = merge_later_tool_runs(with_features(first, {}), [failing])
    assert merged.difference_sentences == (
        "The second measurement of gradient has other results for these features: Flakes.",
    )
    unstable = with_features(first, {"gradient-duplicate": error})
    assert not merge_later_tool_runs(unstable, [failing]).difference_sentences


def update_with_test_code(
    make_run: MakeRun, first: LoadedRun, updates: list[LoadedRun], tools: list[str] | None, code: str, day: int, limit: str
) -> LoadedRun:
    changed = {
        name: {**tool, "start_program": f"{tool['start_program']}-{code}"}
        for name, tool in newer_tools({"gradient": "1.0", "hydra": "1.0", "nix": "3"}).items()
    }
    newer = json.dumps({**DEFINITION, "tools": changed, "known_limits": [limit]})
    definition, rechecked = make_rerun_benchmark(newer, merge_later_tool_runs(first, updates), tools)
    run = make_run({"gradient": 1.0, "hydra": 2.0, "nix": 4.0}, name=f"day-{day}", changes=json.loads(definition))
    prior = first.description.name
    started = f"2026-12-{day}T01:00:00Z"
    return replace(
        run, description=replace(run.description, started=started, prior_complete_run=prior, rechecked_tool=rechecked)
    )


def test_test_code_versions_after_several_updates(make_run: MakeRun) -> None:
    first = make_run(SECONDS)
    [first_limit] = DEFINITION["known_limits"]
    nix = update_with_test_code(make_run, first, [], ["nix"], "second", 26, "second")
    hydra = update_with_test_code(make_run, first, [nix], ["hydra"], "second", 27, "second")
    merged = merge_later_tool_runs(first, [nix, hydra])
    assert merged.test_code_versions() == {"gradient": 1, "hydra": 2, "nix": 2}
    assert merged.benchmark.known_limits == (first_limit, "second")
    other_code = update_with_test_code(make_run, first, [nix], ["hydra"], "third", 27, "third")
    merged = merge_later_tool_runs(first, [nix, other_code])
    assert merged.test_code_versions() == {"gradient": 1, "hydra": 3, "nix": 2}
    assert merged.benchmark.known_limits == (first_limit, "second", "third")
    others = update_with_test_code(make_run, first, [nix], None, "second", 27, "second")
    merged = merge_later_tool_runs(first, [nix, others])
    assert merged.test_code_versions() == {}
    assert merged.benchmark.known_limits == ("second",)


def test_new_tool_joins_after_the_test_code_changed(tmp_path: Path, make_run: MakeRun) -> None:
    first = make_run(SECONDS)
    earlier = merge_later_tool_runs(first, [])
    tools = newer_tools({"gradient": "1.0", "hydra": "1.0", "nix": "3"})
    changed = {name: {**tool, "start_program": f"{tool['start_program']}-new-steps"} for name, tool in tools.items()}
    newer = json.dumps({**DEFINITION, "tools": changed, "known_limits": ["nix has no queue."]})
    with pytest.raises(ValueError, match="Choose the tools to measure with --tools"):
        make_rerun_benchmark(newer, earlier, None)
    definition, rechecked = make_rerun_benchmark(newer, earlier, ["nix"])
    run = make_run({"gradient": 1.01, "nix": 4.0}, name="later", changes=json.loads(definition))
    later = replace(
        run,
        description=replace(
            run.description,
            started="2026-12-26T01:00:00Z",
            prior_complete_run=first.description.name,
            rechecked_tool=rechecked,
        ),
    )
    merged = merge_later_tool_runs(first, [later])
    assert merged.test_code_versions() == {"gradient": 1, "hydra": 1, "nix": 2}
    assert merged.benchmark.known_limits == (*DEFINITION["known_limits"], "nix has no queue.")
    copy_run_to_local_results(first, tmp_path / "benchmark")
    copy_run_to_local_results(later, tmp_path / "benchmark")
    build_website({}, tmp_path / "benchmark", tmp_path / "site")
    for page in ("scheduler/index.html", "scheduler/chain/index.html"):
        assert "nix measured on 2026-12-26 with test code version 2" in (tmp_path / "site" / page).read_text()


def test_folder_of_an_update_is_rejected_and_stopped_updates_are_ignored(tmp_path: Path, make_run: MakeRun) -> None:
    earlier = make_run(SECONDS)
    later = measure_again(make_run, earlier, {"gradient": "1.0", "hydra": "2.0"}, {"gradient": 1.0, "hydra": 3.0})
    earlier.write(tmp_path / "earlier")
    later.write(tmp_path / "new/later")
    assert seconds_of(load_merged_run(tmp_path / "earlier", tmp_path / "new"), "hydra") == pytest.approx(3.0, rel=0.01)
    with pytest.raises(ValueError, match="contains only some tools"):
        load_merged_run(tmp_path / "new/later", tmp_path / "new")
    replace(later, description=replace(later.description, finished=None)).write(tmp_path / "new/later")
    assert seconds_of(load_merged_run(tmp_path / "earlier", tmp_path / "new"), "hydra") == pytest.approx(2.0, rel=0.01)


def test_website_shows_newest_values_and_update_dates(tmp_path: Path, make_run: MakeRun) -> None:
    earlier = make_run(SECONDS)
    later = measure_again(make_run, earlier, {"gradient": "1.0", "hydra": "2.0"}, {"gradient": 1.0, "hydra": 0.5})
    benchmark = tmp_path / "benchmark"
    copy_run_to_local_results(later, benchmark)
    with pytest.raises(ValueError, match="update the missing run"):
        build_website({}, benchmark, tmp_path / "site-without-earlier-run")
    copy_run_to_local_results(earlier, benchmark)
    build_website({}, benchmark, tmp_path / "site")
    overview = (tmp_path / "site/scheduler/index.html").read_text()
    assert "2026-12-25, hydra measured on 2026-12-26" in overview
    assert re.findall(r"<(?:strong|u)>[^<]*</", overview) == ["<u>1.00</", "<strong>0.500</"]
    page = (tmp_path / "site/scheduler/chain/index.html").read_text()
    assert "hydra measured on 2026-12-26" in page and "only some tools" in page
    assert '<a href="../../runs/later/index.html">hydra measured on' in page
    own_page = (tmp_path / "site/runs/later/index.html").read_text()
    assert "without a noise check" not in own_page
    folder = f"benchmark/scheduler/local-results/{earlier.description.name}"
    assert f"--update {folder} --tools hydra" in own_page


def test_failed_check_of_an_update_marks_nothing(tmp_path: Path, make_run: MakeRun) -> None:
    earlier = make_run(SECONDS)
    later = measure_again(
        make_run,
        earlier,
        {"gradient": "1.0", "hydra": "2.0"},
        {"gradient": 1.0, "hydra": 0.5},
        failed_tool="gradient",
    )
    merged = merge_later_tool_runs(earlier, [later])
    assert set(statements(merged).values()) == {ComparisonStatement.NOISE_MEASUREMENTS_UNAVAILABLE}
    failed: list[Measurement] = [item for item in merged.measurements if item.failure]
    assert failed == []
    for run in (earlier, later):
        copy_run_to_local_results(run, tmp_path / "benchmark")
    build_website({}, tmp_path / "benchmark", tmp_path / "site")
    assert "<strong>" not in (tmp_path / "site/scheduler/index.html").read_text()
