# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

LARGE_PACKAGE_COUNT = ROUND_COUNT * UPLOADS_PER_SECOND * (2 * (SECONDS_BEFORE_DOWNLOAD + 1) + MAX_DOWNLOAD_SECONDS)
UPLOAD_TIMES_FILE = "/root/upload-times"
STOP_UPLOADS_FILE = "/root/stop-uploads"
CREATE_LARGE_PACKAGE_SCRIPT = """
file=/root/large-package-$1
head --bytes=$(($2 * 3 / 8 + 1))M /dev/zero | openssl enc -aes-256-ctr -nosalt -pbkdf2 -pass "pass:$1" \
  | base64 | sed p | { head --bytes="$2M" > "$file"; cat > /dev/null; }
nix-store --add "$file"
rm "$file"
"""
PERIODIC_UPLOAD_SCRIPT = """
source /etc/profile
export HOME=/root
upload_package() {{
  start=$(date +%s.%N)
  if XDG_CACHE_HOME=$(mktemp --directory) {upload_command} "$1" > "/root/upload-$2.log" 2>&1 < /dev/null; then
    echo "$start $(date +%s.%N)" >> {times_file}
  else
    echo "failed $(tail --lines=20 "/root/upload-$2.log" | tr '\\n' ' ')" >> {times_file}
  fi
}}
rm --force {stop_file}
echo started > {times_file}
number=0
start_ns=$(date +%s%N)
while [ ! -e {stop_file} ] && read -r package <&3; do
  number=$((number + 1))
  upload_package "$package" $number &
  wait_ns=$((start_ns + number * {upload_start_interval_ns} - $(date +%s%N)))
  if [ $wait_ns -gt 0 ]; then sleep "$(printf '%d.%09d' $((wait_ns / 1000000000)) $((wait_ns % 1000000000)))"; fi
  while [ "$(jobs -r | wc --lines)" -ge {max_running_uploads} ]; do sleep 0.05; done
done 3< <(tail --lines=+{first_line} /root/large-package-paths)
wait
echo ended >> {times_file}
"""


def start_second_client_uploads(upload_command: str, earlier_uploads: int) -> None:
    script = PERIODIC_UPLOAD_SCRIPT.format(
        upload_command=upload_command,
        times_file=UPLOAD_TIMES_FILE,
        stop_file=STOP_UPLOADS_FILE,
        first_line=earlier_uploads + 1,
        upload_start_interval_ns=1_000_000_000 // UPLOADS_PER_SECOND,
        max_running_uploads=MAX_RUNNING_UPLOADS,
    )
    start_background_script(client2, "upload-large-packages", script, UPLOAD_TIMES_FILE)


def stop_uploads_and_return_times() -> list[tuple[float, float]]:
    client2.succeed(f"touch {STOP_UPLOADS_FILE}")
    client2.wait_until_succeeds(f"grep --line-regexp ended {UPLOAD_TIMES_FILE}", timeout=UPLOAD_TIMEOUT_SECONDS)
    client2.succeed(f"cp {UPLOAD_TIMES_FILE} /tmp/shared/upload-times")
    lines = (client2.shared_dir / "upload-times").read_text().splitlines()[1:-1]
    for line in lines:
        if line.startswith("failed"):
            raise ToolFailure(f"An upload failed: {line.removeprefix('failed ')}")
    return [(float(start), float(end)) for start, end in map(str.split, lines)]


def read_second_client_clock() -> float:
    return float(client2.succeed("date +%s.%N"))


def calculate_uploaded_mib_per_second(uploads: list[tuple[float, float]], start: float, end: float) -> float:
    running = [max(0, min(end, upload_end) - max(start, upload_start)) for upload_start, upload_end in uploads]
    durations = [upload_end - upload_start for upload_start, upload_end in uploads]
    finished = sum(seconds / duration for seconds, duration in zip(running, durations, strict=True))
    print(
        f"{len(uploads)} uploads, median {statistics.median(durations):.2f} seconds, longest {max(durations):.2f}."
        f" On average {sum(running) / (end - start):.2f} uploads ran during the download."
    )
    return finished * LARGE_PACKAGE_MIB / (end - start)


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    root_package = client.succeed(
        create_text_packages_command(selected_input, LEVEL_COUNT, PACKAGES_PER_LEVEL, PACKAGE_SIZES_KIB)
    ).strip()
    client.succeed(
        f"echo {root_package} > /root/root-package && nix-store --query --requisites {root_package} > /root/package-paths",
        f"test $(wc --lines < /root/package-paths) -eq {LEVEL_COUNT * PACKAGES_PER_LEVEL + 1}",
        f"{get_upload_command()} {root_package}",
    )
    create_package = CREATE_LARGE_PACKAGE_SCRIPT.replace("$2", str(LARGE_PACKAGE_MIB))
    client2.succeed(
        f"seq --format='{selected_input}-%g' {LARGE_PACKAGE_COUNT}"
        f" | xargs --max-args=1 --max-procs=$(nproc) bash -o errexit -o pipefail -c {shlex.quote(create_package)} create"
        " > /root/large-package-paths",
        f"test $(wc --lines < /root/large-package-paths) -eq {LARGE_PACKAGE_COUNT}",
    )
    wait_for_postgres_statistics()


def measure(selected_input: str) -> None:
    upload_command = get_upload_command()
    root_package = client.succeed("cat /root/root-package").strip()
    download_command = f"{create_download_command(root_package)} > /dev/null"
    seconds: list[float] = []
    seconds_during_uploads: list[float] = []
    uploaded_mib_per_second: list[float] = []
    upload_count = 0
    for round_number in range(2 * ROUND_COUNT):
        restart_cache_and_clear_file_caches()
        replace_empty_store_with_tmpfs()
        sync_and_wait_for_vms_idle(machines_qemu)
        start_second_client_uploads(upload_command, upload_count)
        time.sleep(SECONDS_BEFORE_DOWNLOAD)
        if round_number % 2 == 0:
            uploads = stop_uploads_and_return_times()
            sync_and_wait_for_vms_idle(machines_qemu)
            seconds.append(measure_download_seconds(download_command))
        else:
            start = read_second_client_clock()
            seconds_during_uploads.append(measure_download_seconds(download_command))
            end = read_second_client_clock()
            uploads = stop_uploads_and_return_times()
            uploaded_mib_per_second.append(calculate_uploaded_mib_per_second(uploads, start, end))
        upload_count += len(uploads)
        assert upload_count < LARGE_PACKAGE_COUNT, "The second client had no new packages left."
    print(f"Seconds without uploads: {seconds}\nDuring uploads: {seconds_during_uploads}")
    print(f"Uploaded MiB per second: {uploaded_mib_per_second}")
    save_metric_value("download_seconds_without_uploads", statistics.median(seconds))
    save_metric_value("download_seconds_during_large_uploads", statistics.median(seconds_during_uploads))
    save_metric_value("uploaded_mib_per_second_during_download", statistics.median(uploaded_mib_per_second))


def check(selected_input: str) -> None:
    client.succeed(f"xargs nix store verify --no-trust --store {EMPTY_STORE_DIR} < /root/package-paths")
