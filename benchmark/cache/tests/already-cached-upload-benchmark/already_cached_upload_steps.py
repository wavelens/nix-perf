# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

PACKAGE_COUNT = 10000
PACKAGES_PER_UPLOAD_COMMAND = 1000
FULL_UPLOAD_REPEAT_COUNT = 10
ONE_PACKAGE_COMMAND_COUNT = 100


def time_cached_package_uploads(package_count: int, packages_per_command: int, repeat_count: int = 1) -> float:
    print_paths = f"for repeat in $(seq {repeat_count}); do shuf --head-count={package_count} /root/package-paths; done"
    milliseconds = upload_paths_from_command(get_upload_command(), print_paths, packages_per_command)
    return milliseconds / (package_count * repeat_count)


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    client.succeed(
        create_packages_command(PACKAGE_COUNT, selected_input)
        + f" && xargs --max-procs=8 --max-args=250 {get_upload_command()} < /root/package-paths > /dev/null"
    )
    wait_for_postgres_statistics()
    time_cached_package_uploads(PACKAGES_PER_UPLOAD_COMMAND, PACKAGES_PER_UPLOAD_COMMAND)


def measure(selected_input: str) -> None:
    sent_before = read_client_sent_bytes()
    milliseconds = time_cached_package_uploads(
        PACKAGE_COUNT, PACKAGES_PER_UPLOAD_COMMAND, FULL_UPLOAD_REPEAT_COUNT
    )
    save_metric_value("ms_per_cached_package", milliseconds)
    save_metric_value("sent_bytes_per_cached_package", (read_client_sent_bytes() - sent_before) / (PACKAGE_COUNT * FULL_UPLOAD_REPEAT_COUNT))

    milliseconds = time_cached_package_uploads(ONE_PACKAGE_COMMAND_COUNT, 1)
    save_metric_value("ms_per_upload_command_with_one_cached_package", milliseconds)

    client.succeed("tc qdisc add dev eth1 root netem delay 20ms limit 1000000")
    milliseconds = time_cached_package_uploads(
        PACKAGE_COUNT, PACKAGES_PER_UPLOAD_COMMAND, FULL_UPLOAD_REPEAT_COUNT
    )
    client.succeed("tc qdisc delete dev eth1 root")
    save_metric_value("ms_per_cached_package_with_20_ms_network_delay", milliseconds)


def check(selected_input: str) -> None:
    samples = client.succeed("shuf --head-count=100 /root/package-paths").split()
    client.succeed(shlex.join(["nix", "path-info", "--store", get_binary_cache_url(), *samples]))
