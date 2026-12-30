# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 5
PACKAGE_SHAPES_BY_METRIC = {
    "upload_packages_in_50_levels_seconds": (50, PACKAGE_COUNT // 50),
    "upload_packages_without_dependencies_seconds": (1, PACKAGE_COUNT),
}

def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    for shape in PACKAGE_SHAPES_BY_METRIC.values():
        time_delayed_package_upload(f"{selected_input}-prepare", *shape, client, NETWORK_DELAY_MS)
    wait_for_postgres_statistics()


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {metric: [] for metric in PACKAGE_SHAPES_BY_METRIC}
    for round_number in range(ROUND_COUNT):
        shapes = list(PACKAGE_SHAPES_BY_METRIC.items())
        for metric, shape in shapes if round_number % 2 else reversed(shapes):
            salt = f"{selected_input}-{round_number}"
            seconds[metric].append(time_delayed_package_upload(salt, *shape, client, NETWORK_DELAY_MS))
    print(f"Seconds of each upload: {seconds}")
    for metric, rounds in seconds.items():
        save_metric_value(metric, statistics.median(rounds))


def check(selected_input: str) -> None:
    download_and_verify_package_sets()
