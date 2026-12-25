# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from agent.benchmark_definition import BenchmarkTest
from agent.measurement_order import measurement_order_for_machine_set
from agent.measurements import Measurement
from agent.public_random_value import SECONDS_PER_DAY, time_of_round, verify_round_signature
from agent.result_folders import LoadedRun, RunDescription, RunSource

DEFINITION: dict[str, Any] = {
    "schema_version": 1,
    "type": "scheduler",
    "test": "chain",
    "name": "Build chain",
    "description": "Builds a chain.",
    "machines": {"client": {"vm_names": ["client"], "cpu_cores": 2, "memory_mib": 2048, "disk_mib": 8192}},
    "tools": {name: {"version": "1.0", "start_program": f"/bin/start-{name}"} for name in ("gradient", "hydra")},
    "duplicate_tool": "gradient",
    "possible_inputs": [f"input-{number}" for number in range(8)],
    "timeout_seconds": 5,
    "expected_measurement_minutes": 1,
    "metrics": {"seconds": {"unit": "seconds", "better": "lower", "smallest_relevant_difference": 0.05}},
    "sizes": {
        "single": {"machine_sets": 1, "inputs_per_machine_set": 1, "repetitions": 1},
        "small": {"machine_sets": 3, "inputs_per_machine_set": 2, "repetitions": 2},
        "full": {"machine_sets": 3, "inputs_per_machine_set": 2, "repetitions": 2},
    },
    "known_limits": ["Only <one> chain is measured."],
}
FACTS = {
    "cpu_model": "Test CPU",
    "cpu_threads": 8,
    "memory_gib": 16,
    "load_average_at_start": 0.1,
    "separate_cpu_cores": True,
    "parallel_measurements": 1,
}

ROUND = 1_000_000
SIGNATURE = bytes.fromhex(
    "83ad29e4c409f9470fc2ef02f90214df49e02b441a1a241a82d622d9f608ef98fd8b11a029f1bee9d9e83b45088abe72"
)

MakeRun = Callable[..., LoadedRun]


def create_run(
    seconds: Mapping[str, float],
    size: str = "small",
    source: RunSource = RunSource.LOCAL,
    failed_tool: str | None = None,
    changes: Mapping[str, Any] | None = None,
    name: str = "2026-12-25-scheduler-chain",
) -> LoadedRun:
    definition = json.dumps({**DEFINITION, **(changes or {})})
    benchmark = BenchmarkTest.parse(definition)
    chosen = benchmark.sizes[size]
    is_official = source == RunSource.AWS_PUBLISHED
    random_value = verify_round_signature(ROUND, SIGNATURE) if is_official else bytes(32)
    measurements = []
    for number in range(chosen.machine_sets):
        for item in measurement_order_for_machine_set(benchmark, chosen, random_value, number):
            failure = "check: <b>broken</b>" if item.tool == failed_tool else None
            value = seconds[item.tool] * (1 + 0.001 * number)
            metrics = {} if failure else {"seconds": value}
            measurements.append(
                Measurement(item.machine_set, item.position, item.tool, item.input, item.repetition, metrics, failure)
            )
    description = RunDescription(
        name=name,
        source=source,
        size=size,
        random_value=random_value.hex(),
        random_round=ROUND if is_official else None,
        random_signature_hex=SIGNATURE.hex() if is_official else None,
        revision="a" * 40,
        commit_time=time_of_round(ROUND) - SECONDS_PER_DAY,
        app="scheduler-all-chain",
        started="2026-12-25T01:00:00Z",
        finished="2026-12-25T02:00:00Z",
    )
    return LoadedRun(description, definition, {str(n): FACTS for n in range(chosen.machine_sets)}, measurements)


@pytest.fixture
def make_run() -> MakeRun:
    return create_run


@pytest.fixture
def benchmark_definition(tmp_path: Path) -> Path:
    path = tmp_path / "definition.json"
    path.write_text(json.dumps(DEFINITION))
    return path
