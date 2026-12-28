# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
import math
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from functools import reduce
from pathlib import Path
from typing import Any

from agent.benchmark_definition import BenchmarkTest
from agent.comparison import ComparisonStatement, ToolComparison, compare_measurements
from agent.result_folders import LoadedRun, RunDescription, RunSource, load_run_folder

COMPARED_COMPUTER_FACTS = (
    "machine_type",
    "cpu_model",
    "cpu_threads",
    "memory_gib",
    "separate_cpu_cores",
    "parallel_measurements",
)


@dataclass(frozen=True)
class MergedRun(LoadedRun):
    later_runs_by_tool: Mapping[str, RunDescription]
    noise_checks_of_all_runs: Mapping[str, ToolComparison]
    are_all_runs_complete: bool

    @property
    def is_complete(self) -> bool:
        return self.are_all_runs_complete

    def compare_repeated_tool(self) -> Mapping[str, ToolComparison]:
        return self.noise_checks_of_all_runs


def ensure_same_test_setup(earlier: LoadedRun, later: LoadedRun) -> None:
    def test_setup(run: LoadedRun) -> tuple[Any, ...]:
        benchmark = run.benchmark
        return (
            benchmark.type,
            benchmark.test,
            benchmark.possible_inputs,
            benchmark.size_with_name(run.description.size),
            {name: (metric.unit, metric.better) for name, metric in benchmark.metrics.items()},
            benchmark.features.keys(),
        )

    def computers(run: LoadedRun) -> dict[str, list[Any]]:
        return {number: [facts.get(name) for name in COMPARED_COMPUTER_FACTS] for number, facts in run.environment.items()}

    if {earlier.description.source, later.description.source} != {RunSource.LOCAL}:
        raise ValueError("--update can only update runs made on this computer. Runs made on AWS can't be updated.")
    rechecked = later.description.rechecked_tool or ""
    before, after = earlier.benchmark.tools.get(rechecked), later.benchmark.tools.get(rechecked)
    if not before or not after or before.start_program != after.start_program or test_setup(earlier) != test_setup(later):
        raise ValueError("The test changed since the earlier run. Measure all tools again without --update.")
    if computers(earlier) != computers(later):
        raise ValueError("The earlier run used a different computer.")
    if earlier.description.random_value != later.description.random_value:
        raise ValueError(f"{later.description.name} and {earlier.description.name} have different random values.")


def tools_measured_again(run: LoadedRun) -> set[str]:
    return run.benchmark.tools.keys() - {run.description.rechecked_tool}


def noisier_check(first: ToolComparison, second: ToolComparison) -> ToolComparison:
    def noise(check: ToolComparison) -> tuple[bool, bool, float]:
        is_failed = check.statement not in (
            ComparisonStatement.NO_RELEVANT_DIFFERENCE,
            ComparisonStatement.SINGLE_MACHINE_SET,
        )
        return check.ratio is None, is_failed, abs(math.log(check.ratio or 1))

    return max(first, second, key=noise)


def add_later_tool_run(earlier: MergedRun, later: LoadedRun) -> MergedRun:
    ensure_same_test_setup(earlier, later)
    is_complete = earlier.is_complete and later.is_complete
    rechecked = later.description.rechecked_tool or ""
    noise_checks = {
        name: noisier_check(
            earlier.noise_checks_of_all_runs[name],
            compare_measurements(name, metric, rechecked, earlier.measurements, rechecked, later.measurements, is_complete),
        )
        for name, metric in later.benchmark.metrics.items()
    }
    measured = tools_measured_again(later)
    duplicate = earlier.benchmark.duplicate_labels
    replaced = measured | ({duplicate.duplicate} if duplicate and duplicate.tool in measured else set())
    definition = json.loads(earlier.definition)
    definition["tools"] |= {tool: json.loads(later.definition)["tools"][tool] for tool in measured}
    return MergedRun(
        earlier.description,
        json.dumps(definition),
        earlier.environment,
        [
            *(item for item in earlier.measurements if item.tool not in replaced),
            *(item for item in later.measurements if item.tool in measured),
        ],
        {**earlier.later_runs_by_tool, **dict.fromkeys(measured, later.description)},
        noise_checks,
        is_complete,
    )


def merge_later_tool_runs(complete: LoadedRun, later_runs: Iterable[LoadedRun]) -> MergedRun:
    merged = MergedRun(
        complete.description,
        complete.definition,
        complete.environment,
        complete.measurements,
        {},
        complete.compare_repeated_tool(),
        complete.is_complete,
    )
    finished = [run for run in later_runs if run.description.finished is not None]
    return reduce(add_later_tool_run, sorted(finished, key=lambda run: run.description.started), merged)


def load_merged_run(folder: Path, new_runs_directory: Path) -> MergedRun:
    complete = load_run_folder(folder)
    name = complete.description.name
    if complete.description.prior_complete_run:
        raise ValueError(f"{folder} contains only some tools. Use the folder of {complete.description.prior_complete_run}.")
    paths = [path for parent in (folder.resolve().parent, new_runs_directory) for path in parent.glob("*/run.json")]
    later_runs = {path.parent.name: path.parent for path in paths if json.loads(path.read_text()).get("prior_complete_run") == name}
    return merge_later_tool_runs(complete, map(load_run_folder, later_runs.values()))


def make_rerun_benchmark(definition: str, earlier: MergedRun, chosen_tools: Collection[str] | None) -> tuple[str, str]:
    if not earlier.is_complete:
        raise ValueError("The earlier run stopped before it finished. Measure all tools again without --update.")
    benchmark, measured = BenchmarkTest.parse(definition), earlier.benchmark
    if len(benchmark.tools) == 1 < len(measured.tools):
        raise ValueError(f"This app can only measure one tool. Use {earlier.description.app} with --tools.")
    unchanged = {
        name
        for name, tool in benchmark.tools.items()
        if name in measured.tools and tool.start_program == measured.tools[name].start_program
    }
    chosen = set(benchmark.tools.keys() - unchanged if chosen_tools is None else chosen_tools)
    unknown = chosen - benchmark.tools.keys()
    if unknown:
        raise ValueError(f"Unknown tools: {', '.join(sorted(unknown))}. Known tools: {', '.join(sorted(benchmark.tools))}")
    if not chosen:
        raise ValueError("No tool changed since the earlier run. Choose tools with --tools.")
    failed = {item.tool for item in earlier.measurements if item.failure is not None}
    usable = sorted(unchanged - chosen - failed, key=lambda tool: (tool != measured.duplicate_tool, tool))
    if not usable:
        raise ValueError(
            "--update measures one unchanged tool a second time to check the computer, but the test or every other tool "
            "changed or failed. Measure all tools again without --update."
        )
    data = json.loads(definition)
    data["tools"] = {name: tool for name, tool in data["tools"].items() if name in chosen or name == usable[0]}
    data["duplicate_tool"] = None
    return json.dumps(data), usable[0]
