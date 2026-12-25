# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

GRADIENT_URL = "http://server"


def wait_until_cache_accepts_uploads() -> None:
    server.wait_for_unit("gradient-server.service")
    server.wait_for_open_port(80)


def publish_store_path(store_path: str) -> None:
    login = {"loginname": "admin", "password": "admin_password"}
    token = call_api_from_vm(f"{GRADIENT_URL}/api/v1/auth/basic/login", "POST", login)["message"]
    access = f"GRADIENT_SERVER={GRADIENT_URL} GRADIENT_TOKEN={shlex.quote(token)}"
    server.succeed(f"{access} gradient cache upload main {store_path}")


def restart_cache_and_database() -> None:
    server.succeed("systemctl restart postgresql.service gradient-server.service")


def get_binary_cache_url() -> str:
    return f"{GRADIENT_URL}/cache/main"


def nix_signing_public_key() -> str:
    return str(call_api_from_vm(f"{GRADIENT_URL}/api/v1/caches/main/public-key")["message"])
