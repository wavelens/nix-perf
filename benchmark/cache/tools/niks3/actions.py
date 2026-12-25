# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

def wait_until_cache_accepts_uploads() -> None:
    server.wait_for_unit("niks3.service")
    server.wait_for_open_port(5751)


def publish_store_path(store_path: str) -> None:
    server.succeed(f"niks3 push {store_path}")


def restart_cache_and_database() -> None:
    server.succeed("systemctl restart postgresql.service niks3.service")


def get_binary_cache_url() -> str:
    return str(client.succeed("cat /etc/binary-cache-url"))


def nix_signing_public_key() -> str:
    return str(server.succeed("cat /etc/package-signing-keys/public"))
