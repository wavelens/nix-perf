# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 5
DOWNLOAD_TIMEOUT_SECONDS = 600
SLOW_DOWNLOAD_START_TIMEOUT_SECONDS = 120
SLOW_DOWNLOAD_RECOUNT_TIMEOUT_SECONDS = 5
SECONDS_BEFORE_FAST_DOWNLOAD = 10
RECEIVED_BYTES_OF_STARTED_DOWNLOAD = 2**17
SMALLEST_SLOW_DOWNLOAD_SPEED_SHARE = 0.5
LIST_RECEIVED_BYTES_COMMAND = (
    "{ echo no-download 0; ss --no-header --tcp --info --oneline state established"
    " | awk --field-separator=bytes_received: 'NF > 1 { split($1, columns, \" \"); print columns[3], $2 + 0 }'; }"
)


def save_received_bytes_per_slow_download() -> None:
    client2.succeed(f"{LIST_RECEIVED_BYTES_COMMAND} > /root/earlier-received-bytes")


def wait_until_slow_downloads_received(new_bytes: float, timeout_seconds: float) -> None:
    # QEMU can drop parts of long command output, so the virtual machine counts the downloads itself.
    count_downloads = "NR == FNR { earlier[$1] = $2; next } $2 - earlier[$1] >= new_bytes { count++ } END { print count + 0 }"
    count_command = (
        f"{LIST_RECEIVED_BYTES_COMMAND}"
        f" | awk --assign=new_bytes={new_bytes:.0f} {shlex.quote(count_downloads)} /root/earlier-received-bytes -"
    )
    deadline = time.monotonic() + timeout_seconds
    while (active := int(client2.succeed(count_command))) < SLOW_DOWNLOAD_COUNT:
        if time.monotonic() > deadline:
            details = client2.succeed(
                "ss --no-header --tcp --all | cut --delimiter=' ' --fields=1 | sort | uniq --count",
                "journalctl --unit=slow-downloads --output=cat --lines=5",
            )
            raise ToolFailure(
                f"Only {active} of {SLOW_DOWNLOAD_COUNT} slow downloads received {new_bytes / 1024:.0f} KiB.\n{details}"
            )
        time.sleep(0.1)


def write_slow_download_settings(package: str) -> None:
    url, curl_options, _ = get_cache_url_and_sign_options()
    package_hash = package.removeprefix("/nix/store/").split("-")[0]
    narinfo = client2.succeed(
        f"curl --fail --silent --show-error --location --compressed {curl_options} {url}/{package_hash}.narinfo"
    )
    [file] = re.findall(r"^URL: (\S+)$", narinfo, re.MULTILINE)
    settings = f"url = {url}/{file}\noutput = /dev/null\n" * SLOW_DOWNLOAD_COUNT
    client2.succeed(f"printf %s {shlex.quote(settings)} > /root/slow-downloads")


def start_slow_downloads() -> None:
    _, curl_options, _ = get_cache_url_and_sign_options()
    save_received_bytes_per_slow_download()
    client2.succeed(
        "systemd-run --unit=slow-downloads --collect curl --fail --silent --show-error --location --compressed"
        f" --parallel --parallel-immediate --parallel-max {SLOW_DOWNLOAD_COUNT}"
        f" --limit-rate {SLOW_DOWNLOAD_KIB_PER_SECOND}K {curl_options} --config /root/slow-downloads"
    )
    wait_until_slow_downloads_received(RECEIVED_BYTES_OF_STARTED_DOWNLOAD, SLOW_DOWNLOAD_START_TIMEOUT_SECONDS)


def measure_fast_download_seconds(download_command: str) -> float:
    start = time.monotonic()
    run_client_command_with_timeout(download_command, DOWNLOAD_TIMEOUT_SECONDS)
    seconds = time.monotonic() - start
    print(f"{seconds:.2f} seconds, messages of Nix: {client.succeed('sed /^copying/d /tmp/tool-errors')}")
    return seconds


def measure_seconds_during_slow_downloads(download_command: str) -> float:
    save_received_bytes_per_slow_download()
    start = time.monotonic()
    time.sleep(SECONDS_BEFORE_FAST_DOWNLOAD)
    seconds = measure_fast_download_seconds(download_command)
    bytes_at_full_speed = SLOW_DOWNLOAD_KIB_PER_SECOND * 1024 * (time.monotonic() - start)
    wait_until_slow_downloads_received(
        SMALLEST_SLOW_DOWNLOAD_SPEED_SHARE * bytes_at_full_speed, SLOW_DOWNLOAD_RECOUNT_TIMEOUT_SECONDS
    )
    return seconds


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    client.succeed(create_packages_command(SMALL_PACKAGE_COUNT, selected_input))
    large_package = client.succeed(
        f"head --bytes={SLOW_PACKAGE_MIB}M /dev/urandom > /root/large-package && nix-store --add /root/large-package"
    ).strip()
    client.succeed(
        f"xargs --max-args=250 {get_upload_command()} < /root/package-paths",
        f"{get_upload_command()} {large_package}",
    )
    write_slow_download_settings(large_package)
    wait_for_postgres_statistics()


def measure(selected_input: str) -> None:
    download_command = f"{create_download_command()} $(cat /root/package-paths) > /dev/null"
    seconds: list[float] = []
    seconds_during_slow_downloads: list[float] = []
    for round_number in range(2 * ROUND_COUNT):
        restart_cache_and_clear_file_caches()
        replace_empty_store_with_tmpfs()
        sync_and_wait_for_vms_idle(machines_qemu)
        start_slow_downloads()
        if round_number % 2 == 0:
            client2.succeed("systemctl stop slow-downloads.service")
            time.sleep(SECONDS_BEFORE_FAST_DOWNLOAD)
            seconds.append(measure_fast_download_seconds(download_command))
        else:
            seconds_during_slow_downloads.append(measure_seconds_during_slow_downloads(download_command))
            client2.succeed("systemctl stop slow-downloads.service")
    print(f"Seconds without slow downloads: {seconds}\nWith slow downloads: {seconds_during_slow_downloads}")
    save_metric_value("download_seconds_without_slow_downloads", statistics.median(seconds))
    save_metric_value("download_seconds_with_250_slow_downloads", statistics.median(seconds_during_slow_downloads))


def check(selected_input: str) -> None:
    client.succeed(
        f"xargs nix store verify --no-trust --store {EMPTY_STORE_DIR} < /root/package-paths",
        f"test $(wc --lines < /root/package-paths) -eq {SMALL_PACKAGE_COUNT}",
    )
