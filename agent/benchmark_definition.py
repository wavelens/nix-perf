# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Self

SCHEMA_VERSION = 1
DUPLICATE_SUFFIX = "-duplicate"


@dataclass(frozen=True)
class Metric:
    unit: str
    better: Literal["lower", "higher"]
    smallest_relevant_difference: float
    relevance_description: str = ""

    @property
    def smallest_relevant_difference_ratio(self) -> float:
        return 1 + self.smallest_relevant_difference


@dataclass(frozen=True)
class MeasurementSize:
    machine_sets: int
    inputs_per_machine_set: int
    repetitions: int


@dataclass(frozen=True)
class MachineResources:
    vm_names: Sequence[str]
    cpu_cores: int
    memory_mib: int
    disk_mib: int


@dataclass(frozen=True)
class Tool:
    version: str
    start_program: str


@dataclass(frozen=True)
class DuplicateToolLabels:
    tool: str
    duplicate: str


@dataclass(frozen=True)
class BenchmarkTest:
    type: str
    test: str
    name: str
    description: str
    machines: Mapping[str, MachineResources]
    tools: Mapping[str, Tool]
    duplicate_tool: str | None
    possible_inputs: tuple[str, ...]
    timeout_seconds: int
    expected_measurement_minutes: int
    metrics: Mapping[str, Metric]
    sizes: Mapping[str, MeasurementSize]
    known_limits: tuple[str, ...]
    features: Mapping[str, str] = field(default_factory=dict)
    result_version: int = 1
    test_mode_timeout_seconds: int | None = None

    @classmethod
    def load(cls, path: Path) -> Self:
        return cls.parse(path.read_text())

    @classmethod
    def parse(cls, text: str) -> Self:
        data = json.loads(text)
        version = data.pop("schema_version", None)
        if version != SCHEMA_VERSION:
            raise ValueError(f"The benchmark definition has the schema_version {version}, but this agent needs {SCHEMA_VERSION}.")
        nested = {"machines": MachineResources, "tools": Tool, "metrics": Metric, "sizes": MeasurementSize}
        for field, value_class in nested.items():
            data[field] = {name: value_class(**value) for name, value in data[field].items()}
        for field in ("possible_inputs", "known_limits"):
            data[field] = tuple(data[field])
        return cls(**data)

    @property
    def duplicate_labels(self) -> DuplicateToolLabels | None:
        if self.duplicate_tool is None:
            return None
        return DuplicateToolLabels(self.duplicate_tool, self.duplicate_tool + DUPLICATE_SUFFIX)

    @property
    def tool_labels(self) -> list[str]:
        duplicate = self.duplicate_labels
        return sorted([*self.tools, *([duplicate.duplicate] if duplicate else [])])

    def size_with_name(self, name: str) -> MeasurementSize:
        if name not in self.sizes:
            raise ValueError(f"Unknown size {name}. Known sizes: {', '.join(sorted(self.sizes))}")
        return self.sizes[name]

    def size_of_run(self, name: str, test_mode: bool = False) -> MeasurementSize:
        """The test mode keeps the machine sets of the size, with one input and one measurement per tool."""
        size = self.size_with_name(name)
        return MeasurementSize(size.machine_sets, 1, 1) if test_mode else size

    def timeout_seconds_of_run(self, test_mode: bool = False) -> int:
        if test_mode and self.test_mode_timeout_seconds is not None:
            return min(self.timeout_seconds, self.test_mode_timeout_seconds)
        return self.timeout_seconds

    def expected_minutes_of_run(self, test_mode: bool = False) -> int:
        """The typical duration of one measurement. The test mode has none, so the time limit of one function stands
        for it where that is shorter."""
        if test_mode:
            return min(self.expected_measurement_minutes, self.timeout_seconds_of_run(True) // 60 + 1)
        return self.expected_measurement_minutes

    def tool_name_for_label(self, label: str) -> str:
        duplicate = self.duplicate_labels
        return duplicate.tool if duplicate and label == duplicate.duplicate else label

    def tool_with_label(self, label: str) -> Tool:
        return self.tools[self.tool_name_for_label(label)]


def definition_without_tools(definition: str, left_out: Iterable[str]) -> str:
    """The definition of a run that leaves tools out. The run still measures one tool twice: if that tool is left
    out, the first remaining tool by name takes its place, like in a definition that names no such tool."""
    names = set(left_out)
    if not names:
        return definition
    data = json.loads(definition)
    unknown = sorted(names - data["tools"].keys())
    if unknown:
        raise ValueError(f"Unknown tool {', '.join(unknown)}. Known tools: {', '.join(sorted(data['tools']))}")
    data["tools"] = {name: tool for name, tool in data["tools"].items() if name not in names}
    if not data["tools"]:
        raise ValueError("A run needs at least one tool, but no tool is left.")
    if data["duplicate_tool"] in names:
        data["duplicate_tool"] = min(data["tools"])
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)
