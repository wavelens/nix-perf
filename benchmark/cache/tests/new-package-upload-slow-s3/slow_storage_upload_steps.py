# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 5
DELAY_MS_BY_METRIC = {
    "upload_with_storage_delay_seconds": STORAGE_DELAY_MS,
    "upload_without_storage_delay_seconds": 0,
}


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    for delay_ms in DELAY_MS_BY_METRIC.values():
        time_delayed_package_upload(f"{selected_input}-prepare-{delay_ms}", 1, PACKAGE_COUNT, storage, delay_ms)
    wait_for_postgres_statistics()


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {metric: [] for metric in DELAY_MS_BY_METRIC}
    for round_number in range(ROUND_COUNT):
        delays = list(DELAY_MS_BY_METRIC.items())
        for metric, delay_ms in delays if round_number % 2 else reversed(delays):
            salt = f"{selected_input}-{round_number}-{delay_ms}"
            seconds[metric].append(time_delayed_package_upload(salt, 1, PACKAGE_COUNT, storage, delay_ms))
    print(f"Seconds of each upload: {seconds}")
    for metric, rounds in seconds.items():
        save_metric_value(metric, statistics.median(rounds))


def check(selected_input: str) -> None:
    download_and_verify_package_sets()
