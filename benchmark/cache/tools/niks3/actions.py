# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

def wait_until_cache_accepts_uploads() -> None:
    server.wait_for_unit("niks3.service")
    server.wait_for_open_port(5751)


def get_upload_command() -> str:
    return "niks3 push"


def restart_cache_and_database() -> None:
    server.succeed("systemctl restart postgresql.service niks3.service")


def get_binary_cache_url() -> str:
    return str(client.succeed("cat /etc/binary-cache-url"))


def nix_signing_public_key() -> str:
    return str(server.succeed("cat /etc/package-signing-keys/public"))


def configure_cache_retention() -> None:
    server.succeed("systemctl stop niks3-gc.timer")


def delete_unused_cache_packages(used_packages: list[str]) -> None:
    # The command `niks3 gc` looks for the end only every 2 seconds, so the benchmark uses the same API directly.
    headers = {"Authorization": f"Bearer {client.succeed('cat $NIKS3_AUTH_TOKEN_FILE').strip()}"}
    call_api_from_vm("http://server:5751/api/closures?older-than=336h&force=true", "DELETE", headers=headers)

    def read_result() -> dict[str, Any] | None:
        status: dict[str, Any] = call_api_from_vm("http://server:5751/api/gc/status", headers=headers)
        return None if status["state"] == "running" else status

    result = wait_for_condition(read_result)
    if result["state"] != "succeeded":
        raise ToolFailure(result.get("error", "The deletion failed."))


def upload_with_build_data(output: str, derivation: str | None = None) -> None:
    package = f"'{derivation}^*'" if derivation else output
    run_client_command_with_timeout(f"{get_upload_command()} {package}", UPLOAD_TIMEOUT_SECONDS)


def protect_package_from_deletion(store_path: str) -> None:
    run_client_command_with_timeout(f"niks3 pins create protected {store_path}", UPLOAD_TIMEOUT_SECONDS)
