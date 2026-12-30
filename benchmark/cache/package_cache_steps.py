# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

uploaded_root_packages: list[str] = []


def time_delayed_package_upload(
    salt: str, level_count: int, packages_per_level: int, delayed_machine: Any, delay_ms: int
) -> float:
    create_packages = create_text_packages_command(
        f"{salt}-{level_count}", level_count, packages_per_level, (PACKAGE_SIZE_KIB,)
    )
    root_package = client.succeed(create_packages).strip()
    package_count = int(client.succeed(f"nix-store --query --requisites {root_package} | wc --lines"))
    assert package_count == PACKAGE_COUNT + 1, f"The client created {package_count} packages."
    upload_command = get_upload_command()
    sync_and_wait_for_vms_idle(machines_qemu)
    with slow_vm_network(delayed_machine, delay_ms):
        milliseconds = upload_paths_from_command(upload_command, f"echo {root_package}", 1)
    cached_count = count_cached_packages(root_package)
    assert cached_count == PACKAGE_COUNT + 1, f"The cache offers {cached_count} packages after the upload."
    uploaded_root_packages.append(root_package)
    return milliseconds / 1000


def download_and_verify_package_sets() -> None:
    replace_empty_store_with_tmpfs()
    client.succeed(create_download_command(*uploaded_root_packages))
    downloaded = int(client.succeed(f"nix path-info --all --store {EMPTY_STORE_DIR} | wc --lines"))
    expected = len(uploaded_root_packages) * (PACKAGE_COUNT + 1)
    assert downloaded == expected, f"The client downloaded {downloaded} of {expected} packages."
