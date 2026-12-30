# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 5
PACKAGE_SHAPES_BY_METRIC = {
    "upload_packages_in_50_levels_seconds": (50, PACKAGE_COUNT // 50),
    "upload_packages_without_dependencies_seconds": (1, PACKAGE_COUNT),
}

uploaded_root_packages: list[str] = []


def create_packages_and_time_upload(salt: str, level_count: int, packages_per_level: int) -> float:
    create_packages = create_text_packages_command(
        f"{salt}-{level_count}", level_count, packages_per_level, (PACKAGE_SIZE_KIB,)
    )
    root_package = client.succeed(create_packages).strip()
    package_count = int(client.succeed(f"nix-store --query --requisites {root_package} | wc --lines"))
    assert package_count == PACKAGE_COUNT + 1, f"The client created {package_count} packages."
    upload_command = get_upload_command()
    sync_and_wait_for_vms_idle(machines_qemu)
    with slow_vm_network(client, NETWORK_DELAY_MS):
        milliseconds = upload_paths_from_command(upload_command, f"echo {root_package}", 1)
    list_cached_packages = shlex.join(["nix", "path-info", "--recursive", "--store", get_binary_cache_url(), root_package])
    cached_count = int(client.succeed(f"XDG_CACHE_HOME=$(mktemp --directory) {list_cached_packages} | wc --lines"))
    assert cached_count == PACKAGE_COUNT + 1, f"The cache offers {cached_count} packages after the upload."
    uploaded_root_packages.append(root_package)
    return milliseconds / 1000


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    for shape in PACKAGE_SHAPES_BY_METRIC.values():
        create_packages_and_time_upload(f"{selected_input}-prepare", *shape)
    wait_for_postgres_statistics()


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {metric: [] for metric in PACKAGE_SHAPES_BY_METRIC}
    for round_number in range(ROUND_COUNT):
        shapes = list(PACKAGE_SHAPES_BY_METRIC.items())
        for metric, shape in shapes if round_number % 2 else reversed(shapes):
            seconds[metric].append(create_packages_and_time_upload(f"{selected_input}-{round_number}", *shape))
    print(f"Seconds of each upload: {seconds}")
    for metric, rounds in seconds.items():
        save_metric_value(metric, statistics.median(rounds))


def check(selected_input: str) -> None:
    replace_empty_store_with_tmpfs()
    client.succeed(create_download_command(*uploaded_root_packages))
    downloaded = int(client.succeed(f"nix path-info --all --store {EMPTY_STORE_DIR} | wc --lines"))
    expected = len(uploaded_root_packages) * (PACKAGE_COUNT + 1)
    assert downloaded == expected, f"The client downloaded {downloaded} of {expected} packages."
