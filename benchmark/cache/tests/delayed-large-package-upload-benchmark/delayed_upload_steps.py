# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 5
NETWORK_DELAYS_MS = (0, 100)
PACKAGE_BYTES = PACKAGE_MIB * 2**20


def time_random_package_upload(password: str) -> float:
    package = create_random_package(password, PACKAGE_BYTES)
    upload = f"XDG_CACHE_HOME=$(mktemp --directory) {get_upload_command()} {package} > /root/upload.log 2>&1"
    sync_and_wait_for_vms_idle(machines_qemu)
    earlier_bytes = read_client_sent_bytes()
    start = time.monotonic()
    client.succeed(upload)
    seconds = time.monotonic() - start
    sent_copies = (read_client_sent_bytes() - earlier_bytes) / PACKAGE_BYTES
    assert 1 <= sent_copies < 1.2, f"The client sent {sent_copies:.2f} times the size of the package."
    client.succeed(f"echo {package} >> /root/uploaded-packages")
    return seconds


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    time_random_package_upload(f"{selected_input}-uncounted")
    wait_for_postgres_statistics()


def measure(selected_input: str) -> None:
    seconds: dict[int, list[float]] = {delay: [] for delay in NETWORK_DELAYS_MS}
    for round_number in range(ROUND_COUNT):
        for delay in NETWORK_DELAYS_MS if round_number % 2 == 0 else reversed(NETWORK_DELAYS_MS):
            with slow_vm_network(client, delay, CLIENT_GBIT_PER_SECOND):
                seconds[delay].append(time_random_package_upload(f"{selected_input}-{round_number}-{delay}"))
    print(f"Seconds of each upload by network delay in milliseconds: {seconds}")
    save_metric_value("package_upload_no_delay_median_seconds", statistics.median(seconds[0]))
    save_metric_value("package_upload_100ms_delay_median_seconds", statistics.median(seconds[100]))


def check(selected_input: str) -> None:
    packages = client.succeed("cat /root/uploaded-packages").split()
    assert len(packages) == 1 + ROUND_COUNT * len(NETWORK_DELAYS_MS), f"Unexpected packages: {packages}"
    client.succeed(create_download_command(*packages))
