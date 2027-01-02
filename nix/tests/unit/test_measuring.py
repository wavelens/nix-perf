# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import asyncio
import json
import os
import subprocess
import sys
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from agent import local_run
from agent.__main__ import (
    MeasurementsFailed,
    create_parser,
    main,
    rehearse_publication,
    run_command,
    stop_tool_after_failures_of_run,
)
from agent.benchmark_definition import BenchmarkTest, MachineResources, definition_without_tools
from agent.local_run import RunChoices, run_benchmark, skipped_measurement_failure
from agent.measurement_order import measurement_order_for_machine_set, shuffle_by_public_random
from agent.measurements import (
    read_and_validate_measurements,
    validate_feature_support_results,
    validate_metric_values,
)
from agent.public_random_value import RULE_CHANGE_TIME, round_number_after_commit, time_of_round, verify_round_signature
from agent.virtual_machines import (
    assign_physical_cpu_cores,
    check_virtualisation_usable,
    measure_input,
    read_physical_cpu_cores,
)
from agent.official_run_rules import check_official_run_rules, check_run_for_official_results
from agent.measurements import Measurement
from agent.result_folders import RunSource, copy_results_to_tool_folders, copy_run_to_local_results, load_run_folder
from conftest import DEFINITION, SIGNATURE, MakeRun


def write_program(path: Path, text: str) -> str:
    path.write_text(f"#!/bin/sh\n{text}\n")
    path.chmod(0o755)
    return str(path)


def test_shuffle_matches_recorded_order() -> None:
    assert shuffle_by_public_random(list("abcde"), bytes(32), "example") == list("abdce")
    assert shuffle_by_public_random(list("ecabd"), bytes(32), "example") == list("abdce")
    assert shuffle_by_public_random(list("abcde"), bytes(32), "other") == list("bdace")


def test_order_measures_every_tool_equally(benchmark_definition: Path) -> None:
    benchmark = BenchmarkTest.load(benchmark_definition)
    order = measurement_order_for_machine_set(benchmark, benchmark.sizes["small"], bytes(32), 1)
    assert [item.position for item in order] == list(range(12))
    assert Counter(item.tool for item in order) == {"gradient": 4, "gradient-duplicate": 4, "hydra": 4}
    assert [item.repetition for item in order] == [0] * 6 + [1] * 6
    assert len({item.input for item in order}) == 2


def test_order_needs_enough_inputs(benchmark_definition: Path) -> None:
    benchmark = BenchmarkTest.parse(benchmark_definition.read_text().replace('"inputs_per_machine_set": 2', '"inputs_per_machine_set": 9'))
    with pytest.raises(ValueError, match="needs 9 inputs"):
        measurement_order_for_machine_set(benchmark, benchmark.sizes["small"], bytes(32), 0)


def test_wrong_definition_version_is_rejected(benchmark_definition: Path) -> None:
    with pytest.raises(ValueError, match="schema_version"):
        BenchmarkTest.parse(benchmark_definition.read_text().replace('"schema_version": 1', '"schema_version": 2'))


@pytest.mark.parametrize("value", [0, -1, True, "1", None, float("nan"), float("inf")])
def test_wrong_metric_value_is_rejected(benchmark_definition: Path, value: object) -> None:
    with pytest.raises(ValueError, match="seconds must be a number above 0"):
        validate_metric_values({"seconds": value}, BenchmarkTest.load(benchmark_definition).metrics)


def test_unknown_metric_is_rejected(benchmark_definition: Path) -> None:
    with pytest.raises(ValueError, match="other"):
        validate_metric_values({"seconds": 1, "other": 1}, BenchmarkTest.load(benchmark_definition).metrics)


def test_wrong_features_are_rejected() -> None:
    assert validate_feature_support_results({"flakes": "error"}, {"flakes": "Flakes"}) == {"flakes": "error"}
    with pytest.raises(ValueError, match="flakes, other"):
        validate_feature_support_results({"other": None}, {"flakes": "Flakes"})


def test_broken_measurement_line_is_reported_with_its_number(tmp_path: Path) -> None:
    (tmp_path / "measurements.jsonl").write_text("{}\n")
    with pytest.raises(ValueError, match="measurements.jsonl:1"):
        read_and_validate_measurements(tmp_path / "measurements.jsonl")


def test_cpu_cores_are_never_shared() -> None:
    machines = {"client": MachineResources(["client"], 1, 1, 1), "builder": MachineResources(["builder1", "builder2"], 1, 1, 1)}
    cores = [(number, number + 8) for number in range(8)]
    assignments = assign_physical_cpu_cores(machines, cores, 2)
    used = [thread for item in assignments for threads in item.machines.values() for thread in threads]
    assert assignments[0].machines.keys() == {"client", "builder1", "builder2"}
    assert len(used) == len(set(used)) == 6
    assert set(assignments[0].remaining_threads) == {0, 8, 1, 9}
    assert not {thread % 8 for thread in used} & {thread % 8 for thread in assignments[0].remaining_threads}


def test_too_few_cpu_cores_are_rejected() -> None:
    with pytest.raises(ValueError, match="need 3 physical CPU cores, but only 2"):
        assign_physical_cpu_cores({"client": MachineResources(["client"], 2, 1, 1)}, [(0,), (1,)], 1)


def test_physical_cores_are_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "sched_getaffinity", lambda _: {0, 1, 2, 3})
    for thread, siblings in enumerate(("0,2", "1,3", "0,2", "1,3")):
        (tmp_path / f"cpu{thread}/topology").mkdir(parents=True)
        (tmp_path / f"cpu{thread}/topology/thread_siblings_list").write_text(siblings + "\n")
    assert read_physical_cpu_cores(tmp_path) == [(0, 2), (1, 3)]
    with pytest.raises(ValueError, match="unknown"):
        read_physical_cpu_cores(tmp_path / "missing")


def test_random_value_signature() -> None:
    expected = "b22aad4794f7451896f7a371aa46106fd84d919f3f569acd5b2fddf1d1440af3"
    assert verify_round_signature(1000000, SIGNATURE).hex() == expected


def test_random_value_of_other_round_is_rejected() -> None:
    with pytest.raises(ValueError, match="wrong"):
        verify_round_signature(1000001, SIGNATURE)


@pytest.mark.parametrize("seconds_after_change", range(4))
def test_official_round_is_first_after_commit(seconds_after_change: int) -> None:
    commit_time = RULE_CHANGE_TIME + seconds_after_change
    chosen = round_number_after_commit(commit_time)
    assert time_of_round(chosen) > commit_time >= time_of_round(chosen - 1)


def test_official_round_of_old_commit_starts_one_day_later() -> None:
    commit_time = RULE_CHANGE_TIME - 1
    chosen = round_number_after_commit(commit_time)
    assert time_of_round(chosen) >= commit_time + 86400 > time_of_round(chosen - 1)


def test_measurement_runs_and_cleans_up(tmp_path: Path) -> None:
    result = '{"metrics": {"seconds": 1}, "failure": null, "machines": {}}'
    program = write_program(tmp_path / "start", f"""echo "$2" > "$0.folder"; echo '{result}' > "$2/result.json" """)
    assert asyncio.run(measure_input(program, "input", None, 5, tmp_path / "log")).metrics == {"seconds": 1}
    assert not Path((tmp_path / "start.folder").read_text().strip()).exists()


def test_long_temporary_directory_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tempfile.tempdir", "/tmp/" + "a" * 60)
    with pytest.raises(RuntimeError, match="too long"):
        check_virtualisation_usable([tmp_path])


def test_missing_result_is_a_failure(tmp_path: Path) -> None:
    program = write_program(tmp_path / "start", "exit 1")
    result = asyncio.run(measure_input(program, "input", None, 5, tmp_path / "log"))
    assert result.failure and "gave no result" in result.failure


def test_time_limit_also_stops_child_processes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("agent.virtual_machines.VM_START_LIMIT_SECONDS", 0)
    program = write_program(tmp_path / "start", 'sleep 60 & echo $! > "$0.child"; wait')
    result = asyncio.run(measure_input(program, "input", None, 0.5, tmp_path / "log"))
    assert result.failure and "did not stop in time" in result.failure
    child = Path("/proc") / (tmp_path / "start.child").read_text().strip() / "stat"
    time.sleep(0.1)
    assert not child.exists() or child.read_text().split()[2] == "Z"


def test_closed_terminal_stops_only_once(tmp_path: Path) -> None:
    script = """
import os, signal, time
from agent.__main__ import stop_on_terminal_closed
signal.signal(signal.SIGHUP, stop_on_terminal_closed)
try:
    os.kill(os.getpid(), signal.SIGHUP)
    time.sleep(5)
except KeyboardInterrupt:
    os.kill(os.getpid(), signal.SIGHUP)
    time.sleep(0.1)
    open("cleaned", "w").close()
"""
    subprocess.run([sys.executable, "-c", script], cwd=tmp_path, env={"PYTHONPATH": ":".join(sys.path)}, check=True)
    assert (tmp_path / "cleaned").exists()


def test_whole_run_with_fake_machines(tmp_path: Path, benchmark_definition: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = {"metrics": {"seconds": 1.5}, "failure": None, "machines": {"client": {"kernel": "6"}}}
    good = write_program(tmp_path / "good", f"echo '{json.dumps(result)}' > \"$2/result.json\"")
    bad = write_program(tmp_path / "bad", f"echo '{json.dumps({**result, 'metrics': {}})}' > \"$2/result.json\"")
    text = benchmark_definition.read_text().replace("/bin/start-gradient", good).replace("/bin/start-hydra", bad)
    benchmark_definition.write_text(text)
    monkeypatch.setattr(local_run, "check_virtualisation_usable", lambda: None)
    monkeypatch.setattr(local_run, "read_physical_cpu_cores", lambda: [(0,)])
    choices = RunChoices("small", bytes(32), 1, [0, 2], "a" * 40, 0, "app")
    run = run_benchmark(benchmark_definition.read_text(), tmp_path / "run", choices)
    assert {item.machine_set for item in run.measurements} == {0, 2}
    assert len(run.measurements) == 24
    assert {item.tool for item in run.measurements if item.failure} == {"hydra"}
    assert run.environment["2"]["separate_cpu_cores"] is False
    assert run.description.finished is not None


def test_definition_without_tools_keeps_a_twice_measured_tool() -> None:
    names = ("gradient", "hydra", "nix")
    tools = {name: {"version": "1.0", "start_program": f"/bin/start-{name}"} for name in names}
    text = json.dumps({**DEFINITION, "tools": tools})
    assert definition_without_tools(text, ()) == text
    without_first = BenchmarkTest.parse(definition_without_tools(text, ["gradient"]))
    assert (sorted(without_first.tools), without_first.duplicate_tool) == (["hydra", "nix"], "hydra")
    assert without_first.tool_labels == ["hydra", "hydra-duplicate", "nix"]
    without_others = BenchmarkTest.parse(definition_without_tools(text, ["nix", "hydra", "nix"]))
    assert (sorted(without_others.tools), without_others.duplicate_tool) == (["gradient"], "gradient")
    rest = json.loads(definition_without_tools(text, ["gradient"]))
    assert {**rest, "tools": tools, "duplicate_tool": "gradient"} == json.loads(text)
    with pytest.raises(ValueError, match="Unknown tool attic. Known tools: gradient, hydra, nix"):
        definition_without_tools(text, ["attic"])
    with pytest.raises(ValueError, match="no tool is left"):
        definition_without_tools(text, names)


def test_run_without_a_tool_records_it_and_measures_the_others(
    tmp_path: Path, benchmark_definition: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = {"metrics": {"seconds": 1.5}, "failure": None, "machines": {"client": {"kernel": "6"}}}
    good = write_program(tmp_path / "good", f"echo '{json.dumps(result)}' > \"$2/result.json\"")
    text = benchmark_definition.read_text().replace("/bin/start-gradient", good).replace("/bin/start-hydra", good)
    benchmark_definition.write_text(text)
    monkeypatch.setattr(local_run, "check_virtualisation_usable", lambda: None)
    monkeypatch.setattr(local_run, "read_physical_cpu_cores", lambda: [(0,)])
    monkeypatch.setenv("NIX_PERF_APP", "scheduler-all-chain")
    folder = tmp_path / "run"
    options = ["--size", "single", "--output", str(folder), "--without-tool", "gradient"]
    run_command(create_parser().parse_args(["run", str(benchmark_definition), *options]))
    run = load_run_folder(folder)
    assert run.description.without_tools == ("gradient",)
    assert json.loads((folder / "run.json").read_text())["without_tools"] == ["gradient"]
    assert sorted(run.benchmark.tools) == ["hydra"] and run.benchmark.duplicate_tool == "hydra"
    assert sorted(item.tool for item in run.measurements) == ["hydra", "hydra-duplicate"]
    assert run.is_complete and run.compare_repeated_tool()["seconds"].first_tool == "hydra"
    assert "<dt>Left out</dt><dd>gradient</dd>" in (folder / "index.html").read_text()
    with pytest.raises(ValueError, match="Unknown tool attic"):
        run_command(create_parser().parse_args(["run", str(benchmark_definition), "--without-tool", "attic"]))


def use_fake_machines(tmp_path: Path, definition: Path, monkeypatch: pytest.MonkeyPatch, hydra_metrics: str = '{"seconds": 1.5}') -> None:
    """Both tools save a result and append the request of every measurement to the file requests."""
    result = {"metrics": {"seconds": 1.5}, "failure": None, "machines": {"client": {"kernel": "6"}}}
    record = f'cat "$NIX_PERF_REQUEST" >> {tmp_path}/requests; echo >> {tmp_path}/requests'
    good = write_program(tmp_path / "good", f"{record}; echo '{json.dumps(result)}' > \"$2/result.json\"")
    text = json.dumps({**result, "metrics": json.loads(hydra_metrics)})
    other = write_program(tmp_path / "other", f"{record}; echo '{text}' > \"$2/result.json\"")
    definition.write_text(definition.read_text().replace("/bin/start-gradient", good).replace("/bin/start-hydra", other))
    monkeypatch.setattr(local_run, "check_virtualisation_usable", lambda: None)
    monkeypatch.setattr(local_run, "read_physical_cpu_cores", lambda: [(0,)])
    monkeypatch.setenv("NIX_PERF_APP", "scheduler-all-chain")


def test_test_mode_measures_every_tool_once_per_machine_set_and_stores_nothing(
    tmp_path: Path, benchmark_definition: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    benchmark_definition.write_text(json.dumps({**DEFINITION, "test_mode_timeout_seconds": 2}))
    use_fake_machines(tmp_path, benchmark_definition, monkeypatch)
    folder = tmp_path / "run"
    options = ["--test-mode", "--size", "full", "--output", str(folder)]
    run_command(create_parser().parse_args(["run", str(benchmark_definition), *options]))
    run = load_run_folder(folder)
    assert run.description.test_mode and run.is_complete
    assert Counter((item.machine_set, item.tool) for item in run.measurements) == {
        (number, tool): 1 for number in range(3) for tool in ("gradient", "gradient-duplicate", "hydra")
    }
    requests = [json.loads(line) for line in (tmp_path / "requests").read_text().splitlines() if line]
    assert len(requests) == 9 and all(request["test_mode"] for request in requests)
    assert run.benchmark.timeout_seconds_of_run(True) == 2 and run.benchmark.timeout_seconds_of_run() == 5
    output = capsys.readouterr().out
    assert output.count("TEST MODE: the values of this run are not benchmark results") == 2
    assert "hydra: ok (3)" in output and "Nothing was published." in output
    assert "Test mode: not benchmark results" in (folder / "index.html").read_text()
    for tool in run.benchmark.tools:
        (tmp_path / "benchmark/scheduler/tools" / tool).mkdir(parents=True)
    for copy in (copy_results_to_tool_folders, copy_run_to_local_results):
        with pytest.raises(ValueError, match="is a run in the test mode"):
            copy(run, tmp_path / "benchmark")
    assert not list((tmp_path / "benchmark").rglob("run.json"))
    with pytest.raises(ValueError, match="is a run in the test mode"):
        check_run_for_official_results(run)


def test_test_mode_has_its_own_folder_name_and_default_size(
    tmp_path: Path, benchmark_definition: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake_machines(tmp_path, benchmark_definition, monkeypatch, hydra_metrics='{"seconds": -1}')
    monkeypatch.chdir(tmp_path)
    with pytest.raises(MeasurementsFailed, match="1 of 3 measurements failed"):
        run_command(create_parser().parse_args(["run", str(benchmark_definition), "--test-mode"]))
    [folder] = (tmp_path / "local-results").iterdir()
    assert folder.name.startswith("test-mode-") and folder.name.endswith("-scheduler-chain")
    run = load_run_folder(folder)
    assert run.description.size == "single" and len(run.measurements) == 3
    with pytest.raises(ValueError, match="need --aws or --gradient"):
        run_command(create_parser().parse_args(["run", str(benchmark_definition), "--test-mode", "--official-results"]))


def test_normal_run_keeps_its_run_file_and_request(
    tmp_path: Path, benchmark_definition: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake_machines(tmp_path, benchmark_definition, monkeypatch)
    folder = tmp_path / "run"
    run_command(create_parser().parse_args(["run", str(benchmark_definition), "--size", "single", "--output", str(folder)]))
    assert not {"test_mode", "stop_tool_after_failures"} & json.loads((folder / "run.json").read_text()).keys()
    assert load_run_folder(folder).description.repeat_options == []
    assert not json.loads((tmp_path / "requests").read_text().splitlines()[0])["test_mode"]


def test_tool_stops_after_failures_in_a_row(
    tmp_path: Path, benchmark_definition: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake_machines(tmp_path, benchmark_definition, monkeypatch, hydra_metrics="{}")
    folder = tmp_path / "run"
    options = ["--size", "small", "--machine-set", "1", "--stop-tool-after-failures", "2", "--output", str(folder)]
    with pytest.raises(MeasurementsFailed, match="4 of 12 measurements failed"):
        run_command(create_parser().parse_args(["run", str(benchmark_definition), *options]))
    run = load_run_folder(folder)
    assert run.matches_planned_measurements and run.description.stop_tool_after_failures == 2
    failures = [item.failure or "" for item in run.measurements if item.tool == "hydra"]
    assert [failure.startswith("Not measured: hydra failed 2 measurements in a row") for failure in failures] == [
        False, False, True, True,
    ]  # fmt: skip
    assert len([line for line in (tmp_path / "requests").read_text().splitlines() if line]) == 10
    assert run.description.repeat_options == ["--stop-tool-after-failures", "2"]
    assert "<dt>Stopped tools</dt>" in (folder / "index.html").read_text()
    check_official_run_rules(replace(run.description, size="full", revision="a" * 40), run.benchmark)
    with pytest.raises(ValueError, match="has no effect"):
        run_command(create_parser().parse_args(["run", str(benchmark_definition), "--test-mode", *options]))


def test_test_mode_run_passes_the_checks_of_official_results_without_their_source(make_run: MakeRun) -> None:
    official = make_run({"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}, size="full", source=RunSource.AWS_PUBLISHED)
    description = replace(official.description, source=RunSource.AWS_TRIAL, test_mode=True)
    size = official.benchmark.size_of_run("full", test_mode=True)
    assert (size.machine_sets, size.inputs_per_machine_set, size.repetitions) == (3, 1, 1)
    measurements = [
        Measurement(item.machine_set, item.position, item.tool, item.input, item.repetition, {"seconds": 1.0}, None)
        for number in range(size.machine_sets)
        for item in measurement_order_for_machine_set(
            official.benchmark, size, bytes.fromhex(description.random_value), number
        )
    ]
    run = replace(official, description=description, measurements=measurements)
    rehearse_publication(run, official=True)
    with pytest.raises(ValueError, match="does not contain exactly the planned measurements"):
        first_machine_set = [item for item in measurements if item.machine_set == 0]
        rehearse_publication(replace(run, environment={"0": run.environment["0"]}, measurements=first_machine_set), official=True)
    with pytest.raises(ValueError, match="don't contain exactly the planned measurements"):
        rehearse_publication(replace(run, measurements=measurements[1:]), official=False)
    with pytest.raises(ValueError, match="is a run in the test mode"):
        check_run_for_official_results(run)


def test_exit_code_tells_failed_measurements_from_a_broken_run(
    tmp_path: Path, benchmark_definition: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    use_fake_machines(tmp_path, benchmark_definition, monkeypatch, hydra_metrics="{}")

    def exit_code(*options: str) -> object:
        monkeypatch.setattr(sys, "argv", ["nix-perf", "run", str(benchmark_definition), "--size", "single", *options])
        with pytest.raises(SystemExit) as stopped:
            main()
        return stopped.value.code

    assert exit_code("--output", str(tmp_path / "failed")) == 2
    assert "1 of 3 measurements failed. The run is complete." in capsys.readouterr().err
    assert load_run_folder(tmp_path / "failed").is_complete
    assert exit_code("--output", str(tmp_path / "failed")) == 1
    assert "already exists" in capsys.readouterr().err
    assert exit_code("--output", str(tmp_path / "unknown"), "--without-tool", "attic") == 1
    monkeypatch.setattr(sys, "argv", ["nix-perf", "run", str(benchmark_definition), "--without-tool", "hydra", "--size", "single"])
    monkeypatch.chdir(tmp_path)
    main()


def test_official_runs_stop_a_failing_tool_by_default(benchmark_definition: Path) -> None:
    def chosen(*options: str) -> int | None:
        return stop_tool_after_failures_of_run(create_parser().parse_args(["run", str(benchmark_definition), *options]))

    assert chosen() is None and chosen("--stop-tool-after-failures", "0") is None
    assert chosen("--official-results") == 5
    assert chosen("--official-results", "--stop-tool-after-failures", "0") is None
    assert chosen("--official-results", "--stop-tool-after-failures", "3") == 3
    assert chosen("--official-results", "--test-mode") is None
    assert chosen("--test-mode", "--stop-tool-after-failures", "0") is None


def test_official_results_accept_measurements_left_out_after_failures(make_run: MakeRun) -> None:
    run = make_run({"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}, size="full", source=RunSource.AWS_PUBLISHED)
    measurements = [
        replace(item, metrics={}, failure=skipped_measurement_failure("hydra", 5)) if item.tool == "hydra" else item
        for item in run.measurements
    ]
    stopped = replace(run, description=replace(run.description, stop_tool_after_failures=5), measurements=measurements)
    check_run_for_official_results(stopped)
    assert stopped.description.repeat_options == ["--stop-tool-after-failures", "5"]
