# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

DELAYS_MS = (100, 400)
ROUND_COUNT = 5
PACKAGE_COUNT = 500
PACKAGE_SIZES_KIB = (8, 128)
WITHOUT_DEPENDENCIES = "round_trips_per_download_command_with_500_packages_without_dependencies"
IN_50_LEVELS = "round_trips_per_download_command_with_500_packages_in_50_levels"
PACKAGE_SHAPES_BY_METRIC = {WITHOUT_DEPENDENCIES: (1, 500), IN_50_LEVELS: (50, 10)}

root_package_path_by_metric: dict[str, str] = {}


def upload_packages_to_cache(selected_input: str, metric: str) -> str:
    level_count, packages_per_level = PACKAGE_SHAPES_BY_METRIC[metric]
    salt = f"{selected_input}-{level_count}"
    root_package = client.succeed(
        create_text_packages_command(salt, level_count, packages_per_level, PACKAGE_SIZES_KIB)
    ).strip()
    client.succeed(f"{get_upload_command()} {root_package}")
    return str(root_package)


def count_tcp_connections_since_start() -> int:
    return int(client.succeed("awk '/^Tcp: [0-9]/ { print $6 }' /proc/net/snmp"))


def download_package_and_measure_time_and_connections(root_package: str) -> tuple[float, int]:
    replace_empty_store_with_tmpfs()
    download = create_download_command(root_package)
    connections_before = count_tcp_connections_since_start()
    start = time.monotonic()
    client.succeed(download)
    milliseconds = (time.monotonic() - start) * 1000
    connections = count_tcp_connections_since_start() - connections_before
    downloaded = client.succeed(f"nix path-info --recursive {root_package} --store {EMPTY_STORE_DIR} | wc --lines")
    assert int(downloaded) == PACKAGE_COUNT + 1, f"The client downloaded {downloaded} packages."
    return milliseconds, connections


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    for metric in PACKAGE_SHAPES_BY_METRIC:
        root_package_path_by_metric[metric] = upload_packages_to_cache(selected_input, metric)
    wait_for_postgres_statistics()
    for root_package in root_package_path_by_metric.values():
        download_package_and_measure_time_and_connections(root_package)
    sync_and_wait_for_vms_idle(machines_qemu)


def measure(selected_input: str) -> None:
    connection_counts: list[int] = []
    download_ms: dict[str, dict[int, list[float]]] = {
        metric: {delay: [] for delay in DELAYS_MS} for metric in PACKAGE_SHAPES_BY_METRIC
    }
    for round_number in range(ROUND_COUNT):
        for delay in DELAYS_MS if round_number % 2 == 0 else reversed(DELAYS_MS):
            with slow_vm_network(client, delay):
                for metric, root_package in root_package_path_by_metric.items():
                    milliseconds, connections = download_package_and_measure_time_and_connections(root_package)
                    download_ms[metric][delay].append(milliseconds)
                    if metric == WITHOUT_DEPENDENCIES:
                        connection_counts.append(connections)
    print(f"Milliseconds by delay: {download_ms}. Opened connections: {connection_counts}")
    for metric, milliseconds_by_delay in download_ms.items():
        median_ms = {delay: statistics.median(milliseconds) for delay, milliseconds in milliseconds_by_delay.items()}
        round_trips = count_round_trips(median_ms)
        # Nix requests the metadata of one level after another, then downloads one level after another.
        possible_round_trips = 2 * PACKAGE_SHAPES_BY_METRIC[metric][0]
        assert round_trips >= possible_round_trips, (
            f"{round_trips} round trips are fewer than the {possible_round_trips} that Nix needs."
        )
        save_metric_value(metric, round_trips)
    save_metric_value("new_tcp_connections_per_500_packages", statistics.median(connection_counts))


def check(selected_input: str) -> None:
    replace_empty_store_with_tmpfs()
    for root_package in root_package_path_by_metric.values():
        client.succeed(
            f"{create_download_command(root_package)} --option require-sigs true",
            f"nix store verify --recursive --no-trust --store {EMPTY_STORE_DIR} {root_package}",
        )
