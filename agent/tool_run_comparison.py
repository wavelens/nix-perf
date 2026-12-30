# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import combinations
from typing import Any

from agent.benchmark_definition import BenchmarkTest, Metric
from agent.comparison import (
    ComparisonStatement,
    ToolComparison,
    compare_across_runs,
    required_ratio,
)
from agent.measurements import Measurement
from agent.result_folders import LoadedRun, RunSource

COMPARED_COMPUTER_FACTS = (
    "machine_type",
    "cpu_model",
    "cpu_threads",
    "memory_gib",
    "separate_cpu_cores",
    "parallel_measurements",
)


def run_comparison_fields(run: LoadedRun) -> tuple[Any, ...]:
    benchmark = run.benchmark
    return (
        {tuple(facts.get(name) for name in COMPARED_COMPUTER_FACTS) for facts in run.environment.values()},
        benchmark.machines,
        benchmark.possible_inputs,
        benchmark.result_version,
    )


@dataclass(frozen=True)
class TestToolResults:
    runs: Mapping[str, LoadedRun]
    expected_result_version: int = 1

    @cached_property
    def distinct_runs_newest_first(self) -> list[LoadedRun]:
        runs = {run.description.name: run for run in self.runs.values()}
        return sorted(runs.values(), key=lambda run: run.description.started, reverse=True)

    @property
    def newest_run(self) -> LoadedRun:
        return self.distinct_runs_newest_first[0]

    @cached_property
    def newest_result_version(self) -> int:
        return max(run.benchmark.result_version for run in self.runs.values())

    @cached_property
    def benchmarks_with_newest_version(self) -> list[BenchmarkTest]:
        benchmarks = [run.benchmark for run in reversed(self.distinct_runs_newest_first)]
        return [benchmark for benchmark in benchmarks if benchmark.result_version == self.newest_result_version]

    @cached_property
    def metrics(self) -> Mapping[str, Metric]:
        return dict(item for benchmark in self.benchmarks_with_newest_version for item in benchmark.metrics.items())

    @cached_property
    def features(self) -> Mapping[str, str]:
        return dict(item for benchmark in self.benchmarks_with_newest_version for item in benchmark.features.items())

    @cached_property
    def comparable_tool_groups(self) -> list[list[str]]:
        groups: list[tuple[tuple[Any, ...], list[str]]] = []
        for run in self.distinct_runs_newest_first:
            fields = run_comparison_fields(run)
            known = next((tools for other, tools in groups if other == fields), None)
            if known is None:
                groups.append((fields, self.tool_names_for_run(run)))
            else:
                known.extend(self.tool_names_for_run(run))
        return [tools for _, tools in groups]

    @property
    def largest_tool_group(self) -> list[str]:
        return max(self.comparable_tool_groups, key=len)

    @cached_property
    def noise_check_results(self) -> dict[str, Mapping[str, ToolComparison]]:
        return {run.description.name: run.compare_repeated_tool() for run in self.distinct_runs_newest_first}

    @cached_property
    def comparisons(self) -> list[ToolComparison]:
        same_run = {
            (item.metric, item.first_tool, item.second_tool): item
            for run in self.distinct_runs_newest_first
            for item in run.compare_tools()
        }
        found = []
        for name in sorted(self.metrics):
            for first, second in combinations(sorted(self.runs), 2):
                if self.runs[first] is not self.runs[second]:
                    found.append(self.compare_tools_across_runs(name, first, second))
                elif self.tool_metric_values(first, name) is not None and (name, first, second) in same_run:
                    found.append(same_run[name, first, second])
        return found

    def tool_names_for_run(self, run: LoadedRun) -> list[str]:
        return sorted(tool for tool, own_run in self.runs.items() if own_run is run)

    def tool_metric_values(self, tool: str, metric_name: str) -> list[Measurement] | None:
        run, metric = self.runs[tool], self.metrics[metric_name]
        measured = run.benchmark.metrics.get(metric_name)
        if measured is None or (measured.unit, measured.better) != (metric.unit, metric.better):
            return None
        return [item for item in run.measurements if item.tool == tool]

    def required_ratio(self, tool: str, metric_name: str) -> float:
        noise_checks = self.noise_check_results[self.runs[tool].description.name]
        return required_ratio(self.metrics[metric_name], noise_checks.get(metric_name))

    def compare_tools_across_runs(self, metric_name: str, first: str, second: str) -> ToolComparison:
        first_values, second_values = (self.tool_metric_values(tool, metric_name) for tool in (first, second))
        first_run, second_run = self.runs[first], self.runs[second]
        is_comparable = any({first, second} <= set(tools) for tools in self.comparable_tool_groups)
        limit = max(self.required_ratio(tool, metric_name) for tool in (first, second))
        statement = None
        if not is_comparable:
            statement = ComparisonStatement.NOT_COMPARABLE
        elif (
            not first_values
            or not second_values
            or not (first_run.is_complete and second_run.is_complete)
            or any(item.failure is not None for item in (*first_values, *second_values))
        ):
            statement = ComparisonStatement.FAILED_MEASUREMENTS
        if statement is not None:
            return ToolComparison(metric_name, first, second, None, None, None, statement, limit)
        return compare_across_runs(
            metric_name, self.metrics[metric_name], first, first_values or [], second, second_values or [], limit
        )

    def warning_reasons(self) -> dict[str, list[str]]:
        newest_version = max(self.expected_result_version, self.newest_result_version)
        reasons: dict[str, list[str]] = {}
        for tool, run in sorted(self.runs.items()):
            if run.description.source == RunSource.LOCAL:
                reasons.setdefault(tool, []).append("Measured on a local computer, not an official result")
            if run.description.source.is_trial:
                reasons.setdefault(tool, []).append("Trial run, not an official result")
            if run.benchmark.result_version < newest_version:
                reasons.setdefault(tool, []).append("Measured with an older version of the test")
            if tool not in self.largest_tool_group:
                reasons.setdefault(tool, []).append(
                    "Not comparable with the other tools because the computers, inputs, or test versions differ"
                )
        return reasons


@dataclass(frozen=True)
class ResultSelections:
    published: TestToolResults | None
    newest: TestToolResults

    def page_results_by_published_only_switch(self, has_choice: bool) -> dict[str | None, TestToolResults | None]:
        """Results for both options go under the key None."""
        if not has_choice or (self.published and self.published.runs == self.newest.runs):
            return {None: self.newest}
        return {"published": self.published, "newest": self.newest}


def results_for_run(run: LoadedRun, expected_result_version: int = 1) -> TestToolResults:
    return TestToolResults(dict.fromkeys(run.benchmark.tools, run), expected_result_version)


def newest_finished_run_per_tool(runs: Iterable[LoadedRun]) -> dict[str, LoadedRun]:
    finished = [run for run in runs if run.description.finished is not None]
    return {
        tool: run for run in sorted(finished, key=lambda run: run.description.started) for tool in run.benchmark.tools
    }


def select_latest_runs(runs: Sequence[LoadedRun], expected_result_version: int) -> ResultSelections:
    published = newest_finished_run_per_tool(run for run in runs if run.description.source.is_published)
    return ResultSelections(
        TestToolResults(published, expected_result_version) if published else None,
        TestToolResults(newest_finished_run_per_tool(runs), expected_result_version),
    )
