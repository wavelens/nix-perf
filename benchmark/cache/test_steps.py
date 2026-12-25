# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EMPTY_STORE_DIR = "/root/empty-store"


def read_client_received_bytes() -> int:
    return int(client.succeed("cat /sys/class/net/eth1/statistics/rx_bytes"))


def get_downloaded_package_store_path(selected_input: str) -> str:
    return str(server.succeed(f"realpath /etc/package-links/{selected_input}")).strip()


def prepare(selected_input: str) -> None:
    wait_until_cache_accepts_uploads()
    publish_store_path(get_downloaded_package_store_path(selected_input))
    storage.succeed("systemctl restart garage.service")
    storage.wait_for_open_port(3900)
    restart_cache_and_database()
    wait_until_cache_accepts_uploads()
    for machine in (server, storage):
        machine.succeed("sync && echo 3 > /proc/sys/vm/drop_caches")


def measure(selected_input: str) -> None:
    store_path = get_downloaded_package_store_path(selected_input)
    download = ["nix-store", "--realise", store_path, "--store", EMPTY_STORE_DIR]
    download += ["--option", "substituters", get_binary_cache_url()]
    download += ["--option", "trusted-public-keys", nix_signing_public_key()]
    received_before = read_client_received_bytes()
    with save_elapsed_seconds("seconds"):
        client.succeed(shlex.join(download))
    save_metric_value("client_received_megabytes", (read_client_received_bytes() - received_before) / 1e6)


def check(selected_input: str) -> None:
    store_path = get_downloaded_package_store_path(selected_input)
    list_packages = f"nix path-info --recursive {store_path}"
    expected = set(server.succeed(list_packages).split())
    downloaded = set(client.succeed(f"{list_packages} --store {EMPTY_STORE_DIR}").split())
    assert downloaded == expected, f"The client misses the packages {expected - downloaded}."
    client.succeed(f"nix store verify --recursive --no-trust --store {EMPTY_STORE_DIR} {store_path}")
