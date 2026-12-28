# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import asyncio
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from agent.benchmark_definition import BenchmarkTest
from agent.machine_facts import collect_machine_facts
from agent.measure_again import ensure_same_test_setup
from agent.measurement_order import PendingMeasurement, measurement_order_for_machine_set
from agent.measurements import Measurement, validate_feature_support_results, validate_metric_values
from agent.result_folders import LoadedRun, RunDescription, RunSource, load_run_folder
from agent.virtual_machines import (
    CpuAssignment,
    MeasurementResult,
    assign_physical_cpu_cores,
    check_virtualisation_usable,
    measure_input,
    read_physical_cpu_cores,
)


@dataclass(frozen=True)
class RunChoices:
    size: str
    random_value: bytes
    parallel_measurements: int
    machine_sets: Sequence[int] | None
    revision: str
    commit_time: int
    app: str
    prior_complete_run: LoadedRun | None = None
    rechecked_tool: str | None = None


def current_time() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_run_name(benchmark: BenchmarkTest) -> str:
    return f"{datetime.now(UTC):%Y-%m-%d-%H%M%S}-{benchmark.type}-{benchmark.test}"


def finished_measurement(
    pending: PendingMeasurement, result: MeasurementResult, benchmark: BenchmarkTest
) -> Measurement:
    if result.failure is not None:
        return Measurement(**asdict(pending), metrics={}, failure=result.failure)
    try:
        metrics = validate_metric_values(result.metrics, benchmark.metrics)
        feature_errors = validate_feature_support_results(result.feature_errors, benchmark.features)
    except ValueError as error:
        return Measurement(**asdict(pending), metrics={}, failure=str(error))
    return Measurement(
        **asdict(pending),
        metrics=metrics,
        failure=None,
        feature_errors=feature_errors,
        feature_partial_reasons=dict(result.feature_partial_reasons),
    )


def choose_cpu_assignments(benchmark: BenchmarkTest, choices: RunChoices) -> Sequence[CpuAssignment | None]:
    try:
        return assign_physical_cpu_cores(benchmark.machines, read_physical_cpu_cores(), choices.parallel_measurements)
    except ValueError as error:
        if choices.parallel_measurements > 1:
            raise
        print(f"warning: {error} The virtual machines share all cores, so the results are less exact.", flush=True)
        return [None]


async def measure_all(
    benchmark: BenchmarkTest, pending: Sequence[PendingMeasurement], assignments: Sequence[CpuAssignment | None], folder: Path
) -> dict[str, Mapping[str, Mapping[str, str]]]:
    waiting = iter(pending)
    machines: dict[str, Mapping[str, Mapping[str, str]]] = {}
    finished = 0

    async def measure_one_after_another(assignment: CpuAssignment | None) -> None:
        nonlocal finished
        for item in waiting:
            log = folder / "logs" / f"{item.machine_set}-{item.position:04}-{item.tool}.log"
            program = benchmark.tool_with_label(item.tool).start_program
            result = await measure_input(program, item.input, assignment, 3 * benchmark.timeout_seconds, log)
            if result.machines:
                machines[item.tool] = result.machines
            measurement = finished_measurement(item, result, benchmark)
            with (folder / "measurements.jsonl").open("a") as file:
                file.write(measurement.to_json_line())
            finished += 1
            values = [f"{name}={value:.3f}" for name, value in measurement.metrics.items()]
            values += [
                f"{name}={'partly' if name in measurement.feature_partial_reasons else error is None}"
                for name, error in measurement.feature_errors.items()
            ]
            text = measurement.failure or " ".join(values)
            print(f"[{finished}/{len(pending)}] {item.tool} {item.input}: {text}", flush=True)

    async with asyncio.TaskGroup() as group:
        for assignment in assignments:
            group.create_task(measure_one_after_another(assignment))
    return machines


def run_benchmark(definition: str, folder: Path, choices: RunChoices) -> LoadedRun:
    check_virtualisation_usable()
    benchmark = BenchmarkTest.parse(definition)
    size = benchmark.size_with_name(choices.size)
    machine_sets = choices.machine_sets if choices.machine_sets is not None else range(size.machine_sets)
    if not all(0 <= number < size.machine_sets for number in machine_sets):
        raise ValueError(f"The size {choices.size} has only the machine sets 0 to {size.machine_sets - 1}.")
    assignments = choose_cpu_assignments(benchmark, choices)

    description = RunDescription(
        name=folder.name,
        source=RunSource.LOCAL,
        size=choices.size,
        random_value=choices.random_value.hex(),
        revision=choices.revision,
        commit_time=choices.commit_time,
        app=choices.app,
        started=current_time(),
        prior_complete_run=choices.prior_complete_run.description.name if choices.prior_complete_run else None,
        rechecked_tool=choices.rechecked_tool,
    )
    facts = {**collect_machine_facts(), "separate_cpu_cores": None not in assignments}
    facts["parallel_measurements"] = choices.parallel_measurements
    environment = {str(number): {**facts, "virtual_machines": {}} for number in machine_sets}
    if choices.prior_complete_run:
        ensure_same_test_setup(choices.prior_complete_run, LoadedRun(description, definition, environment, []))
    (folder / "logs").mkdir(parents=True)
    LoadedRun(description, definition, {}, []).write(folder)

    for number in machine_sets:
        (folder / "environment.json").write_text(json.dumps(environment, indent=2, sort_keys=True) + "\n")
        order = measurement_order_for_machine_set(benchmark, size, choices.random_value, number)
        environment[str(number)]["virtual_machines"] = asyncio.run(measure_all(benchmark, order, assignments, folder))
    (folder / "environment.json").write_text(json.dumps(environment, indent=2, sort_keys=True) + "\n")
    replace(description, finished=current_time()).write(folder / "run.json")
    return load_run_folder(folder)
