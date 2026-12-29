# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

GROUP_COUNT = 100
NEW_PACKAGE_COUNT = 10_000
SECONDS_WITHOUT_DELETION = 30
UPLOAD_TIMES_FILE = "/root/upload-times"
STOP_UPLOADS_FILE = "/root/stop-uploads"
PACKAGE_UPLOAD_TIME_LOG_SCRIPT = """
source /etc/profile
export HOME=/root
echo started > {times_file}
while [ ! -e {stop_file} ] && read -r package <&3; do
  start=$(date +%s%N)
  if ! {upload_command} "$package" > /root/upload.log 2>&1 < /dev/null; then
    echo "failed $(tail --lines=20 /root/upload.log | tr '\\n' ' ')" >> {times_file}
    exit
  fi
  echo "$start $(date +%s%N) $package" >> {times_file}
done 3< /root/package-paths
echo ended >> {times_file}
"""


def read_client_clock_ns() -> int:
    return int(client.succeed("date +%s%N"))


def stop_uploads_and_read_times() -> list[tuple[int, int, str]]:
    client.succeed(f"touch {STOP_UPLOADS_FILE}")
    client.wait_until_succeeds(f"tail --lines=1 {UPLOAD_TIMES_FILE} | grep --extended-regexp '^(ended|failed)'")
    client.succeed(f"cp {UPLOAD_TIMES_FILE} /tmp/shared/upload-times")
    lines = (client.shared_dir / "upload-times").read_text().splitlines()
    if lines[-1].startswith("failed"):
        raise ToolFailure(f"Upload {len(lines) - 1} failed: {lines[-1].removeprefix('failed ')}")
    uploads = [line.split() for line in lines[1:-1]]
    assert len(uploads) < NEW_PACKAGE_COUNT, "The client had no new packages left during the deletion."
    return [(int(start), int(end), package) for start, end, package in uploads]


def average_ms(durations: list[int]) -> float:
    print(f"{len(durations)} uploads, longest {max(durations) / 1e6} ms")
    return statistics.mean(durations) / 1e6


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    configure_cache_retention()
    client.succeed(create_packages_command(NEW_PACKAGE_COUNT, selected_input))
    upload_package_set("unused", GROUP_COUNT, selected_input)
    advance_vm_clocks(days=15)
    upload_package_set("used", GROUP_COUNT, selected_input)
    wait_for_postgres_statistics()
    sync_and_wait_for_vms_idle(machines_qemu)


def measure(selected_input: str) -> None:
    upload_script = PACKAGE_UPLOAD_TIME_LOG_SCRIPT.format(
        times_file=UPLOAD_TIMES_FILE, stop_file=STOP_UPLOADS_FILE, upload_command=get_upload_command()
    )
    start_background_script(client, "upload-new-packages", upload_script, UPLOAD_TIMES_FILE)
    time.sleep(10)
    start_without_deletion = read_client_clock_ns()
    time.sleep(SECONDS_WITHOUT_DELETION)
    deletion_start = read_client_clock_ns()
    uploaded_before = client.succeed(f"awk 'NF == 3 {{ print $3 }}' {UPLOAD_TIMES_FILE}").split()
    delete_unused_cache_packages(read_group_top_store_paths("used") + uploaded_before)
    deletion_end = read_client_clock_ns()
    uploads = stop_uploads_and_read_times()

    save_metric_value(
        "ms_per_upload_without_deletion",
        average_ms([end - start for start, end, _ in uploads if start_without_deletion < start and end < deletion_start]),
    )
    save_metric_value(
        "ms_per_upload_while_deleting_packages",
        average_ms([end - start for start, end, _ in uploads if deletion_start < end and start < deletion_end]),
    )


def check(selected_input: str) -> None:
    check_only_used_packages_stay(["unused"], "used")
    new_packages = "/root/new-packages"
    client.succeed(f"awk 'NF == 3 {{ print $3 }}' {UPLOAD_TIMES_FILE} > {new_packages}")
    client.execute(f"{create_download_command()} --keep-going $(cat {new_packages}) > /dev/null")
    uploaded, missing = client.succeed(
        f"wc --lines < {new_packages}",
        f"while read -r package; do [ -e {EMPTY_STORE_DIR}$package ] || echo $package; done < {new_packages} | wc --lines",
    ).split()
    error = f"{missing} of {uploaded} new packages couldn't be downloaded after the deletion." if int(missing) else None
    save_feature_support("keeps-new-packages", error)
