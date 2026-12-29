# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from functools import cache

GRADIENT_URL = "http://server"


def wait_until_cache_accepts_uploads() -> None:
    server.wait_for_unit("gradient-server.service")
    server.wait_for_open_port(80)


@cache
def create_admin_session(date: str) -> str:
    login = {"loginname": "admin", "password": "admin_password"}
    return str(call_api_from_vm(f"{GRADIENT_URL}/api/v1/auth/basic/login", "POST", login)["message"])


def log_in_as_admin() -> str:
    return create_admin_session(server.succeed("date --iso-8601"))


def create_gradient_command(subcommand: str) -> str:
    token = shlex.quote(log_in_as_admin())
    return f"env GRADIENT_SERVER={GRADIENT_URL} GRADIENT_TOKEN={token} gradient {subcommand}"


def get_upload_command() -> str:
    return create_gradient_command("cache upload main")


def restart_cache_and_database() -> None:
    server.succeed("systemctl restart postgresql.service gradient-server.service")


def get_binary_cache_url() -> str:
    return f"{GRADIENT_URL}/cache/main"


def nix_signing_public_key() -> str:
    return str(call_api_from_vm(f"{GRADIENT_URL}/api/v1/caches/main/public-key")["message"])


def configure_cache_retention() -> None:
    pass


def delete_unused_cache_packages(used_packages: list[str]) -> None:
    last_run = "SELECT last_started_at, last_finished_at IS NOT NULL FROM fleet_pass_run WHERE pass = 15"
    query = f"runuser -u postgres -- psql --tuples-only --no-align gradient --command {shlex.quote(last_run)}"

    def read_last_run() -> list[str]:
        return str(server.succeed(query)).strip().split("|")

    previous_start = read_last_run()[0]
    headers = {"Authorization": f"Bearer {log_in_as_admin()}"}
    call_api_from_vm(f"{GRADIENT_URL}/api/v1/admin/maintenance/gc", "POST", headers=headers)
    wait_for_condition(lambda: (run := read_last_run())[0] != previous_start and run[1] == "t")


def upload_with_build_data(output: str, derivation: str | None = None) -> None:
    run_client_command_with_timeout(f"{get_upload_command()} {output}", UPLOAD_TIMEOUT_SECONDS)


def protect_package_from_deletion(store_path: str) -> None:
    pin = create_gradient_command(f"cache nar pin main {Path(store_path).name[:32]}")
    run_client_command_with_timeout(pin, UPLOAD_TIMEOUT_SECONDS)
