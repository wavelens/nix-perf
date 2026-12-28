# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

PACKAGE_BYTES = 2 * 2**30
DOWNLOAD_COUNT = 3


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    list_packages = "nix-store --query --requisites $(realpath /etc/package-links/*) | sort"
    list_files = "xargs -I% sh -c 'find % -type f -print0 | sort --zero-terminated'"
    random_bytes = f"openssl enc -aes-256-ctr -nosalt -pbkdf2 -pass pass:{selected_input} < /dev/zero"
    client.succeed(
        f"({list_packages} | shuf --random-source=<({random_bytes}) | {list_files} | xargs --null cat || true)"
        f" 2> /dev/null | head --bytes={PACKAGE_BYTES} > /root/large-package",
        f"test $(stat --format=%s /root/large-package) -eq {PACKAGE_BYTES}",
        "nix-store --add /root/large-package > /root/large-package-path",
        "echo small > /root/small-package",
        f"{get_upload_command()} $(nix-store --add /root/small-package)",
    )


def measure_seconds_and_cpu_seconds(command: str) -> tuple[float, float]:
    sync_and_wait_for_vms_idle(machines_qemu)
    cpu_start = sum_vm_cpu_time_seconds()
    start = time.monotonic()
    client.succeed(command)
    seconds = time.monotonic() - start
    sync_and_wait_for_vms_idle(machines_qemu)
    return seconds, sum_vm_cpu_time_seconds() - cpu_start


def save_speed_and_cpu_time(direction: str, seconds: float, cpu_seconds: float) -> None:
    save_metric_value(f"{direction}_mib_per_second", PACKAGE_BYTES / 2**20 / seconds)
    save_metric_value(f"{direction}_cpu_seconds_per_gib", cpu_seconds / (PACKAGE_BYTES / 2**30))


def measure(selected_input: str) -> None:
    package = client.succeed("cat /root/large-package-path").strip()
    save_speed_and_cpu_time("upload", *measure_seconds_and_cpu_seconds(f"{get_upload_command()} {package}"))

    downloads: list[tuple[float, float]] = []
    received_before = read_client_received_bytes()
    for _ in range(DOWNLOAD_COUNT):
        restart_cache_and_clear_file_caches()
        replace_empty_store_with_tmpfs()
        downloads.append(measure_seconds_and_cpu_seconds(create_download_command(package)))
    received_bytes = (read_client_received_bytes() - received_before) / DOWNLOAD_COUNT
    seconds, cpu_seconds = zip(*downloads, strict=True)
    print(f"Seconds and CPU seconds of each download: {downloads}")
    save_speed_and_cpu_time("download", statistics.median(seconds), statistics.median(cpu_seconds))
    save_metric_value("download_percent_of_package_size", received_bytes * 100 / PACKAGE_BYTES)


def check(selected_input: str) -> None:
    client.succeed(f"cmp /root/large-package {EMPTY_STORE_DIR}$(cat /root/large-package-path)")
