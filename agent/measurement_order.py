# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from itertools import product

from agent.benchmark_definition import BenchmarkTest, MeasurementSize


@dataclass(frozen=True)
class PendingMeasurement:
    machine_set: int
    position: int
    tool: str
    input: str
    repetition: int


def shuffle_by_public_random(items: Sequence[str], random_value: bytes, purpose: str) -> list[str]:
    prefix = random_value + b"\0" + purpose.encode() + b"\0"
    return sorted(items, key=lambda item: sha256(prefix + item.encode()).digest())


def measurement_order_for_machine_set(
    benchmark: BenchmarkTest, size: MeasurementSize, random_value: bytes, machine_set: int
) -> list[PendingMeasurement]:
    count = size.inputs_per_machine_set
    if count > len(benchmark.possible_inputs):
        raise ValueError(
            f"{benchmark.test} needs {count} inputs per machine set, but has only {len(benchmark.possible_inputs)}."
        )
    inputs = shuffle_by_public_random(benchmark.possible_inputs, random_value, f"inputs/{machine_set}")[:count]
    combinations = [json.dumps(pair, separators=(",", ":")) for pair in product(benchmark.tool_labels, inputs)]
    ordered = [
        (repetition, *json.loads(combination))
        for repetition in range(size.repetitions)
        for combination in shuffle_by_public_random(combinations, random_value, f"order/{machine_set}/{repetition}")
    ]
    return [
        PendingMeasurement(machine_set, position, tool, name, repetition)
        for position, (repetition, tool, name) in enumerate(ordered)
    ]
