# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

ROUND_COUNT = 4


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    for number in range(ROUND_COUNT):
        for package in ("many-files", "one-file"):
            folder = f"/root/{package}-{number}"
            client.succeed(
                f"cp --recursive --no-preserve=mode,ownership /etc/nixpkgs-source/. {folder}",
                f"find {folder} -type f -print0 | xargs --null sed --in-place \"1~20i {selected_input} {package} {number}\"",
            )
        client.succeed(
            f"nix-store --dump /root/one-file-{number} > /root/packed-{number}",
            f"nix-store --add /root/many-files-{number} > /root/many-files-path-{number}",
            f"nix-store --add /root/packed-{number} > /root/one-file-path-{number}",
            f"rm --recursive /root/many-files-{number} /root/one-file-{number} /root/packed-{number}",
        )
    client.succeed("echo small > /root/small-package", f"{get_upload_command()} $(nix-store --add /root/small-package)")


def measure_command_seconds(command: str) -> float:
    sync_and_wait_for_vms_idle(machines_qemu)
    start = time.monotonic()
    client.succeed(command)
    return time.monotonic() - start


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {}
    for number in range(ROUND_COUNT):
        packages = ("many_files", "one_file") if number % 2 else ("one_file", "many_files")
        paths = {package: read_package_path(package, number) for package in packages}
        for package, path in paths.items():
            upload_seconds = measure_command_seconds(f"{get_upload_command()} {path}")
            seconds.setdefault(f"upload_{package}_seconds", []).append(upload_seconds)
        for package, path in paths.items():
            restart_cache_and_clear_file_caches()
            replace_empty_store_with_tmpfs()
            download_seconds = measure_command_seconds(create_download_command(path))
            seconds.setdefault(f"download_{package}_seconds", []).append(download_seconds)
            client.succeed(f"diff --recursive --no-dereference {path} {EMPTY_STORE_DIR}{path}")
    print(f"Seconds of each round: {seconds}")
    for name, values in seconds.items():
        save_metric_value(name, statistics.median(values))


def read_package_path(package: str, number: int) -> str:
    return client.succeed(f"cat /root/{package.replace("_", "-")}-path-{number}").strip()


def check(selected_input: str) -> None:
    pass
