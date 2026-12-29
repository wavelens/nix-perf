# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 5
LEVEL_COUNT = 10
PACKAGES_PER_LEVEL = 50
PACKAGE_SIZES_KIB = (1024, 256)


def create_package_set(name: str, salt: str) -> None:
    create_packages = create_text_packages_command(salt, LEVEL_COUNT, PACKAGES_PER_LEVEL, PACKAGE_SIZES_KIB)
    client.succeed(f"{create_packages} > /root/{name}")


def create_package_set_upload_command(package_set: str) -> str:
    return f"XDG_CACHE_HOME=$(mktemp --directory) {get_upload_command()} $(cat /root/{package_set})"


def upload_package_set(package_set: str) -> float:
    sync_and_wait_for_vms_idle(machines_qemu)
    start = time.monotonic()
    client.succeed(f"{create_package_set_upload_command(package_set)} > /root/upload.log 2>&1")
    return time.monotonic() - start


def kill_upload_after_sent_bytes(package_set: str, byte_limit: int) -> None:
    sync_and_wait_for_vms_idle(machines_qemu)
    client.succeed(
        f"end=$(($({READ_SENT_BYTES_COMMAND}) + {byte_limit}))\n"
        f"setsid sh -c {shlex.quote(create_package_set_upload_command(package_set))} > /root/upload.log 2>&1 &\n"
        "upload=$!\n"
        f"while test $({READ_SENT_BYTES_COMMAND}) -lt $end; do\n"
        "  kill -0 $upload || { cat /root/upload.log >&2; exit 1; }\n"
        "  sleep 0.005\n"
        "done\n"
        "kill -KILL -- -$upload",
        timeout=UPLOAD_TIMEOUT_SECONDS,
    )


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    create_package_set("warm-up", f"{selected_input}-warm-up")
    for number in range(ROUND_COUNT):
        create_package_set(f"complete-{number}", f"{selected_input}-complete-{number}")
        create_package_set(f"interrupted-{number}", f"{selected_input}-interrupted-{number}")
    upload_package_set("warm-up")
    wait_for_postgres_statistics()


def measure(selected_input: str) -> None:
    complete_seconds, restart_seconds, sent_copies = [], [], []
    for number in range(ROUND_COUNT):
        start_bytes = read_client_sent_bytes()
        complete_seconds.append(upload_package_set(f"complete-{number}"))
        complete_bytes = read_client_sent_bytes() - start_bytes
        kill_upload_after_sent_bytes(f"interrupted-{number}", complete_bytes // 2)
        restart_seconds.append(upload_package_set(f"interrupted-{number}"))
        sent_copies.append((read_client_sent_bytes() - start_bytes - complete_bytes) / complete_bytes)
    print(f"Seconds without interruption: {complete_seconds}, after an interruption: {restart_seconds}")
    print(f"Sent copies: {sent_copies}")
    save_metric_value("upload_seconds_after_interruption", statistics.median(restart_seconds))
    save_metric_value("upload_seconds_without_interruption", statistics.median(complete_seconds))
    save_metric_value("sent_copies_with_interruption", statistics.median(sent_copies))


def check(selected_input: str) -> None:
    packages = client.succeed("sed --separate '$a\\' /root/interrupted-*").split()
    assert len(packages) == ROUND_COUNT, f"Expected {ROUND_COUNT} package sets, but found {packages}."
    client.succeed(create_download_command(*packages))
