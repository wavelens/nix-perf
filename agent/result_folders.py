# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from enum import StrEnum
from functools import cached_property
from pathlib import Path
from typing import Any, Self

from agent.benchmark_definition import BenchmarkTest
from agent.comparison import (
    ToolComparison,
    compare_measurements,
    compare_tool_pairs,
    keep_measurements_without_failures_for_both_labels,
)
from agent.measurement_order import PendingMeasurement, measurement_order_for_machine_set
from agent.measurements import Measurement, read_and_validate_measurements, write_measurements

RUN_SCHEMA_VERSION = 1


class RunSource(StrEnum):
    LOCAL = "local"
    AWS_TRIAL = "aws-trial"
    AWS_PUBLISHED = "aws-published"
    GRADIENT_TRIAL = "gradient-trial"
    GRADIENT_PUBLISHED = "gradient-published"

    @property
    def is_published(self) -> bool:
        """Official results, measured on rented machines or on exec workers, published on the website."""
        return self in PUBLISHED_SOURCES

    @property
    def is_trial(self) -> bool:
        return self in (RunSource.AWS_TRIAL, RunSource.GRADIENT_TRIAL)


PUBLISHED_SOURCES = frozenset({RunSource.AWS_PUBLISHED, RunSource.GRADIENT_PUBLISHED})


@dataclass(frozen=True)
class RunDescription:
    name: str
    source: RunSource
    size: str
    random_value: str
    revision: str
    commit_time: int
    app: str
    started: str
    finished: str | None = None
    random_round: int | None = None
    random_signature_hex: str | None = None
    without_tools: tuple[str, ...] = ()
    test_mode: bool = False
    stop_tool_after_failures: int | None = None

    @property
    def without_tools_options(self) -> list[str]:
        """Command line options that make a run leave out the same tools."""
        return [option for tool in self.without_tools for option in ("--without-tool", tool)]

    @property
    def repeat_options(self) -> list[str]:
        """Command line options, besides the size and the random value, that make a run measure the same way."""
        options = self.without_tools_options
        if self.test_mode:
            options.append("--test-mode")
        if self.stop_tool_after_failures is not None:
            options += ["--stop-tool-after-failures", str(self.stop_tool_after_failures)]
        return options

    @property
    def has_full_commit_hash(self) -> bool:
        return re.fullmatch("[0-9a-f]{40}", self.revision) is not None

    @classmethod
    def load(cls, path: Path) -> Self:
        data = json.loads(path.read_text())
        version = data.pop("schema_version", None)
        if version != RUN_SCHEMA_VERSION:
            raise ValueError(f"{path}: schema_version is {version}, but this agent needs {RUN_SCHEMA_VERSION}.")
        for removed_field in ("prior_complete_run", "rechecked_tool"):
            if data.pop(removed_field, None) is not None:
                raise ValueError(
                    f"{path}: This run has a {removed_field} field, but the agent dropped support for that field."
                )
        return cls(**{**data, "source": RunSource(data["source"]), "without_tools": tuple(data.get("without_tools", ()))})

    def write(self, path: Path) -> None:
        values = asdict(self)
        # Runs without these options keep the run.json of earlier versions.
        for name, default in (("test_mode", False), ("stop_tool_after_failures", None)):
            if values[name] == default:
                del values[name]
        path.write_text(json.dumps({"schema_version": RUN_SCHEMA_VERSION, **values}, indent=2) + "\n")


@dataclass(frozen=True)
class LoadedRun:
    description: RunDescription
    definition: str
    environment: Mapping[str, Mapping[str, Any]]
    measurements: Sequence[Measurement]

    @cached_property
    def benchmark(self) -> BenchmarkTest:
        return BenchmarkTest.parse(self.definition)

    @property
    def matches_planned_measurements(self) -> bool:
        benchmark = self.benchmark
        size = benchmark.size_of_run(self.description.size, self.description.test_mode)
        random_value = bytes.fromhex(self.description.random_value)
        planned = [
            pending
            for number in sorted(map(int, self.environment))
            for pending in measurement_order_for_machine_set(benchmark, size, random_value, number)
        ]
        measured = [
            PendingMeasurement(item.machine_set, item.position, item.tool, item.input, item.repetition)
            for item in sorted(self.measurements, key=lambda item: (item.machine_set, item.position))
        ]
        return measured == planned

    @property
    def is_complete(self) -> bool:
        return self.description.finished is not None and self.matches_planned_measurements

    def compare_repeated_tool(self) -> Mapping[str, ToolComparison]:
        benchmark = self.benchmark
        labels = benchmark.duplicate_labels
        if labels is None:
            return {}
        measurements = keep_measurements_without_failures_for_both_labels(
            self.measurements, (labels.tool, labels.duplicate)
        )
        is_complete = self.is_complete and bool(measurements)
        return {
            name: compare_measurements(
                name,
                metric,
                labels.tool,
                labels.duplicate,
                measurements,
                is_complete,
                metric.smallest_relevant_difference_ratio,
            )
            for name, metric in benchmark.metrics.items()
        }

    def compare_tools(self) -> list[ToolComparison]:
        benchmark = self.benchmark
        if benchmark.duplicate_tool is None:
            return []
        return compare_tool_pairs(
            self.measurements, sorted(benchmark.tools), benchmark.metrics, self.compare_repeated_tool(), self.is_complete
        )

    def write(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.description.write(folder / "run.json")
        (folder / "definition.json").write_text(self.definition)
        (folder / "environment.json").write_text(json.dumps(self.environment, indent=2, sort_keys=True) + "\n")
        write_measurements(folder / "measurements.jsonl", self.measurements)


def load_run_folder(folder: Path) -> LoadedRun:
    return LoadedRun(
        RunDescription.load(folder / "run.json"),
        (folder / "definition.json").read_text(),
        json.loads((folder / "environment.json").read_text()),
        read_and_validate_measurements(folder / "measurements.jsonl"),
    )


def combine_run_results(runs: Sequence[LoadedRun]) -> LoadedRun:
    first = runs[0]

    def shared_description(run: LoadedRun) -> RunDescription:
        return replace(run.description, started="", finished=None)

    for run in runs:
        if run.definition != first.definition or shared_description(run) != shared_description(first):
            raise ValueError(f"The results of {first.description.name} come from different runs.")
    measurements = sorted(
        (measurement for run in runs for measurement in run.measurements),
        key=lambda measurement: (measurement.machine_set, measurement.position),
    )
    positions = {(measurement.machine_set, measurement.position) for measurement in measurements}
    if len(positions) != len(measurements):
        raise ValueError(f"The results of {first.description.name} contain the same measurement twice.")
    finished = [run.description.finished for run in runs]
    description = replace(
        first.description,
        started=min(run.description.started for run in runs),
        finished=None if None in finished else max(time for time in finished if time),
    )
    environment = {name: facts for run in runs for name, facts in run.environment.items()}
    return LoadedRun(description, first.definition, environment, measurements)


def check_run_is_no_test_mode_run(description: RunDescription) -> None:
    if description.test_mode:
        raise ValueError(
            f"{description.name} is a run in the test mode. Its values are not benchmark results, so nothing stores them."
        )


def copy_results_to_tool_folders(run: LoadedRun, benchmark_directory: Path) -> list[Path]:
    check_run_is_no_test_mode_run(run.description)
    return write_results_to_tool_folders(run, benchmark_directory)


def write_results_to_tool_folders(run: LoadedRun, benchmark_directory: Path) -> list[Path]:
    benchmark = run.benchmark
    if run.description.finished is None:
        raise ValueError(f"The run {run.description.name} did not finish.")
    folders = []
    for tool in benchmark.tools:
        duplicate = benchmark.duplicate_labels
        labels = {tool, duplicate.duplicate} if duplicate and tool == duplicate.tool else {tool}
        tool_directory = benchmark_directory / benchmark.type / "tools" / tool
        if not tool_directory.is_dir():
            raise ValueError(f"The folder {tool_directory} does not exist.")
        folder = tool_directory / "results" / run.description.name
        if folder.exists():
            raise ValueError(f"The folder {folder} already exists.")
        folders.append((folder, [measurement for measurement in run.measurements if measurement.tool in labels]))
    for folder, measurements in folders:
        replace(run, measurements=measurements).write(folder)
    return [folder for folder, _ in folders]


def check_run_can_be_stored_locally(description: RunDescription) -> None:
    check_run_is_no_test_mode_run(description)
    if description.finished is None:
        raise ValueError(f"The run {description.name} did not finish.")
    if description.source.is_published:
        raise ValueError(f"{description.name} is an official run. Official runs don't belong in local-results.")


def copy_run_to_local_results(run: LoadedRun, benchmark_directory: Path) -> Path:
    check_run_can_be_stored_locally(run.description)
    folder = benchmark_directory / run.benchmark.type / "local-results" / run.description.name
    if folder.exists():
        raise ValueError(f"The folder {folder} already exists.")
    run.write(folder)
    return folder


def load_runs_from_local_results(benchmark_directory: Path) -> list[LoadedRun]:
    runs = [load_run_folder(path.parent) for path in sorted(benchmark_directory.glob("*/local-results/*/run.json"))]
    for run in runs:
        check_run_can_be_stored_locally(run.description)
    return runs


def load_runs_from_tool_folders(benchmark_directory: Path) -> list[LoadedRun]:
    runs = combine_runs_in_tool_folders(benchmark_directory)
    for run in runs:
        check_run_is_no_test_mode_run(run.description)
    return runs


def combine_runs_in_tool_folders(benchmark_directory: Path) -> list[LoadedRun]:
    parts: dict[tuple[str, str], list[LoadedRun]] = {}
    for path in sorted(benchmark_directory.glob("*/tools/*/results/*/run.json")):
        parts.setdefault((path.parts[-6], path.parent.name), []).append(load_run_folder(path.parent))
    runs = [combine_run_results(part) for part in parts.values()]
    for run in runs:
        missing = set(run.benchmark.tool_labels) - {measurement.tool for measurement in run.measurements}
        if missing:
            raise ValueError(f"The run {run.description.name} has no results for {', '.join(sorted(missing))}.")
    return runs
