# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

def wait_until_cache_accepts_uploads() -> None:
    server.wait_for_unit("harmonia.socket")
    server.wait_for_open_port(5000)


def publish_store_path(store_path: str) -> None:
    # harmonia serves the Nix store of the server, which already contains the package.
    server.succeed(f"nix path-info {store_path}")


def restart_cache_and_database() -> None:
    server.succeed("systemctl restart harmonia.service")


def get_binary_cache_url() -> str:
    return "http://server:5000"


def nix_signing_public_key() -> str:
    return str(server.succeed("cat /etc/package-signing-keys/public"))
