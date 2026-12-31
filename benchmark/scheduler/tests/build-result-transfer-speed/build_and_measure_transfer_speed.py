# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

BUILD_TIMEOUT_SECONDS = 1200
ROUND_COUNT = 5


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    for name in REPOSITORY_NAMES:
        evaluate_and_build_flake(name, BUILD_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    size = json.loads(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/large-file/result_size.json"))
    seconds: dict[str, list[float]] = {name: [] for name in REPOSITORY_NAMES}
    cpu_seconds: dict[str, list[float]] = {name: [] for name in REPOSITORY_NAMES}
    for round_number in range(ROUND_COUNT):
        for name in REPOSITORY_NAMES[round_number:] + REPOSITORY_NAMES[:round_number]:
            commit_new_input(name, ["input"])
            package = client.succeed(f"nix eval --raw {REPOSITORIES_DIRECTORY}/{name}#hydraJobs.job.outPath")
            sync_and_wait_for_vms_idle(machines_qemu)
            cpu_start = sum_vm_cpu_time_seconds()
            start = time.monotonic()
            evaluate_and_build_flake(name, BUILD_TIMEOUT_SECONDS)
            seconds[name].append(time.monotonic() - start)
            check_packages_listed([package])
            sync_and_wait_for_vms_idle(machines_qemu, count_steady_cpu_as_idle=False)
            cpu_seconds[name].append(sum_vm_cpu_time_seconds() - cpu_start)
            verify_delivered_package(package)

    def median_difference(values: dict[str, list[float]], name: str) -> float:
        return statistics.median(
            kept - deleted for kept, deleted in zip(values[name], values[f"deleted-{name}"], strict=True)
        )

    print(f"Seconds: {seconds}. CPU seconds: {cpu_seconds}.")
    mebibytes = size["totalBytes"] / 2**20
    save_metric_value(
        "build_result_transfer_mebibytes_per_second", mebibytes / median_difference(seconds, "large-file")
    )
    save_metric_value("small_file_transfer_speed", mebibytes / median_difference(seconds, "small-files"))
    save_metric_value(
        "cpu_seconds_per_gib", median_difference(cpu_seconds, "large-file") * 1024 / mebibytes
    )


def check(selected_input: str) -> None:
    pass
