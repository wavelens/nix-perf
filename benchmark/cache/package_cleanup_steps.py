# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

GROUP_PACKAGE_COUNT = 100


def count_cached_files() -> int:
    s3_files = storage.succeed("garage bucket info packages | awk '$1 == \"Objects:\" { print $2 }'")
    server_files = server.succeed(
        "ls /nix/store | wc --lines; if [ -d /var/lib/gradient ]; then find /var/lib/gradient -type f | wc --lines; fi"
    )
    return sum(int(count) for count in (s3_files + server_files).split())


def advance_vm_clocks(days: int) -> None:
    for vm in machines_qemu:
        vm.succeed(f"date --set='+{days} days'")


def read_group_top_store_paths(set_name: str) -> list[str]:
    return str(client.succeed(f"cat /root/{set_name}")).split()


def upload_package_set(set_name: str, group_count: int, selected_input: str) -> int:
    files_before = count_cached_files()
    create_packages = ["nix-instantiate", "--eval", "--strict", "--json", "--read-write-mode"]
    create_packages += ["--argstr", "salt", f"{selected_input}-{set_name}"]
    create_packages += ["--arg", "groupCount", str(group_count), "/etc/dependent-random-packages.nix"]
    client.succeed(
        f"{shlex.join(create_packages)} | jq --raw-output '.[]' > /root/{set_name}"
        f" && xargs --max-procs=8 --max-args=25 {get_upload_command()} < /root/{set_name} > /dev/null"
    )
    uploaded_files = count_cached_files() - files_before
    package_count = group_count * GROUP_PACKAGE_COUNT
    assert uploaded_files >= package_count, (
        f"The upload of {package_count} packages added only {uploaded_files} files."
    )
    return uploaded_files


def check_only_used_packages_stay(unused_sets: list[str], used_set: str) -> None:
    path_info = shlex.join(["nix", "path-info", "--store", get_binary_cache_url()])
    unused_files = " ".join(f"/root/{name}" for name in unused_sets)
    client.succeed(
        f"for path in $(cat {unused_files}); do if {path_info} $path 2> /dev/null; then exit 1; fi; done",
        f"{path_info} $(cat /root/{used_set}) > /dev/null",
    )
    for store_path in read_group_top_store_paths(used_set)[::100]:
        client.succeed(create_download_command(store_path))
