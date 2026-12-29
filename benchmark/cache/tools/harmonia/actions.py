# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

def wait_until_cache_accepts_uploads() -> None:
    server.wait_for_unit("harmonia.socket")
    server.wait_for_open_port(5000)


def get_upload_command() -> str:
    # harmonia serves the Nix store of the server and has no upload of its own.
    return "nix copy --no-check-sigs --to ssh-ng://server"


def restart_cache_and_database() -> None:
    server.succeed("systemctl restart harmonia.service")


def get_binary_cache_url() -> str:
    return "http://server:5000"


def nix_signing_public_key() -> str:
    return str(server.succeed("cat /etc/package-signing-keys/public"))


def configure_cache_retention() -> None:
    server.succeed("nix-store --gc")


def delete_unused_cache_packages(used_packages: list[str]) -> None:
    roots = "/nix/var/nix/gcroots/used-packages"
    server.succeed(
        f"rm --recursive --force {roots} && mkdir {roots} && ln --symbolic --target-directory={roots} {shlex.join(used_packages)}",
        "nix-store --gc",
    )


def upload_with_build_data(output: str, derivation: str | None = None) -> None:
    upload = f"{get_upload_command()} {output}"
    if derivation:
        copy_log = f"nix store copy-log --to ssh-ng://server {derivation}"
        upload = f"{get_upload_command()} {derivation} '{derivation}^*' && {copy_log}"
    run_client_command_with_timeout(upload, UPLOAD_TIMEOUT_SECONDS)


def protect_package_from_deletion(store_path: str) -> None:
    server.succeed(f"nix-store --realise {store_path} --add-root /nix/var/nix/gcroots/protected")
