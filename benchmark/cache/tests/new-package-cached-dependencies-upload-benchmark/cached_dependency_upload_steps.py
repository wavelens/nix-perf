# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 5
DEPENDENCY_COUNTS_BY_METRIC = {
    "upload_with_cached_dependencies_ms": LEVEL_COUNT * PACKAGES_PER_LEVEL,
    "upload_new_package_without_dependencies_ms": 0,
}


def count_cached_packages(package: str) -> int:
    list_packages = shlex.join(["nix", "path-info", "--recursive", "--store", get_binary_cache_url(), package])
    return int(client.succeed(f"XDG_CACHE_HOME=$(mktemp --directory) {list_packages} | wc --lines"))


def measure_cached_dependency_upload_ms(salt: str, metric: str) -> float:
    dependencies = (
        client.succeed("cat /root/cached-dependencies").split() if DEPENDENCY_COUNTS_BY_METRIC[metric] else []
    )
    dependency_list = " ".join(f'"{path}"' for path in dependencies)
    packages = client.succeed(
        f"nix-instantiate --eval --raw --read-write-mode --argstr salt {salt}-{metric}"
        f" --arg packageCount {UPLOADS_PER_ROUND} --arg packageSizeKib {PACKAGE_SIZE_KIB}"
        f" --arg dependencies '[ {dependency_list} ]'"
        " /etc/text-packages-with-dependencies.nix"
    ).split()
    assert len(set(packages)) == UPLOADS_PER_ROUND, f"The client created {len(set(packages))} new packages."
    upload_command = get_upload_command()
    sync_and_wait_for_vms_idle(machines_qemu)
    with slow_vm_network(client, NETWORK_DELAY_MS):
        milliseconds = upload_paths_from_command(upload_command, shlex.join(["printf", "%s\\n", *packages]), 1)
    for package in (packages[0], packages[-1]):
        cached_count = count_cached_packages(package)
        expected = DEPENDENCY_COUNTS_BY_METRIC[metric] + 1
        assert cached_count == expected, f"The cache offers {cached_count} of {expected} packages after the upload."
    return milliseconds / UPLOADS_PER_ROUND


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    dependency_root = client.succeed(
        create_text_packages_command(selected_input, LEVEL_COUNT, PACKAGES_PER_LEVEL, (1,))
        + f" --arg dependenciesPerPackage {DEPENDENCIES_PER_PACKAGE}"
    ).strip()
    client.succeed(
        f"nix-store --query --references {dependency_root} > /root/cached-dependencies",
        f"xargs {get_upload_command()} < /root/cached-dependencies",
    )
    for metric in DEPENDENCY_COUNTS_BY_METRIC:
        measure_cached_dependency_upload_ms(f"{selected_input}-prepare", metric)
    wait_for_postgres_statistics()


def measure(selected_input: str) -> None:
    milliseconds: dict[str, list[float]] = {metric: [] for metric in DEPENDENCY_COUNTS_BY_METRIC}
    for round_number in range(ROUND_COUNT):
        metrics = list(milliseconds)
        for metric in metrics if round_number % 2 else reversed(metrics):
            milliseconds[metric].append(measure_cached_dependency_upload_ms(f"{selected_input}-{round_number}", metric))
    print(f"Milliseconds per upload command: {milliseconds}")
    for metric, rounds in milliseconds.items():
        save_metric_value(metric, statistics.median(rounds))


def check(selected_input: str) -> None:
    pass
