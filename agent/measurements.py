# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

from agent.benchmark_definition import Metric


@dataclass(frozen=True)
class Measurement:
    machine_set: int
    position: int
    tool: str
    input: str
    repetition: int
    metrics: dict[str, float]
    failure: str | None

    def to_json_line(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, allow_nan=False) + "\n"


def read_and_validate_measurements(path: Path) -> list[Measurement]:
    measurements = []
    for number, line in enumerate(path.read_text().splitlines(), start=1):
        try:
            measurement = Measurement(**json.loads(line))
        except (ValueError, TypeError) as error:
            raise ValueError(f"{path}:{number}: this line is not a valid measurement ({error}).") from error
        if bool(measurement.metrics) == bool(measurement.failure):
            raise ValueError(f"{path}:{number}: a measurement needs either metrics or a failure.")
        measurements.append(measurement)
    return measurements


def write_measurements(path: Path, measurements: Iterable[Measurement]) -> None:
    path.write_text("".join(measurement.to_json_line() for measurement in measurements))


def validate_metric_values(values: Mapping[str, object], metrics: Mapping[str, Metric]) -> dict[str, float]:
    unknown = sorted(values.keys() - metrics.keys())
    if unknown:
        raise ValueError(f"The test saved metrics that its default.nix does not list: {', '.join(unknown)}")
    valid = {}
    for name in metrics:
        value = values.get(name)
        if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"The metric {name} must be a number above 0, but it is {value!r}.")
        valid[name] = float(value)
    return valid
