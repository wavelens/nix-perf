# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

PACKAGE_BYTES = 512 * 2**20
ROUND_COUNT = 5


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    create_large_package(server, selected_input, PACKAGE_BYTES)
    server.succeed(f"{get_upload_command()} $(cat /root/large-package-path)")


def measure_seconds_and_server_cpu_seconds(download: Callable[[], object]) -> tuple[float, float]:
    restart_cache_and_clear_file_caches()
    replace_empty_store_with_tmpfs()
    sync_and_wait_for_vms_idle(machines_qemu)
    cpu_start_ms = read_vm_cpu_time_ms(server) + read_vm_cpu_time_ms(storage)
    start = time.monotonic()
    download()
    seconds = time.monotonic() - start
    return seconds, (read_vm_cpu_time_ms(server) + read_vm_cpu_time_ms(storage) - cpu_start_ms) / 1000


def measure(selected_input: str) -> None:
    command = create_download_command(server.succeed("cat /root/large-package-path").strip())
    one_client: list[tuple[float, float]] = []
    all_clients: list[tuple[float, float]] = []
    for _ in range(ROUND_COUNT):
        one_client.append(measure_seconds_and_server_cpu_seconds(lambda: client.succeed(command)))
        all_clients.append(measure_seconds_and_server_cpu_seconds(lambda: run_command_on_all_clients(command)))
    print(f"Seconds and server CPU seconds with one client: {one_client}\nWith all clients: {all_clients}")
    save_metric_value("download_seconds_1_client", statistics.median(seconds for seconds, _ in one_client))
    all_seconds, all_cpu_seconds = zip(*all_clients, strict=True)
    save_metric_value("download_seconds_8_clients", statistics.median(all_seconds))
    save_metric_value("server_and_storage_cpu_seconds_8_clients", statistics.median(all_cpu_seconds))


def check(selected_input: str) -> None:
    package = server.succeed("cat /root/large-package-path").strip()
    expected = server.succeed("sha256sum < /root/large-package")
    downloaded = run_command_on_all_clients(f"sha256sum < {EMPTY_STORE_DIR}{package}")
    assert set(downloaded) == {expected}, f"Expected the checksum {expected}, but the clients have {downloaded}."
