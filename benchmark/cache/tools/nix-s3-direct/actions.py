# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

def wait_until_cache_accepts_uploads() -> None:
    storage.wait_for_unit("garage-create-bucket-key.service")


def create_copy_command(url_options: str = "") -> str:
    options = f"compression=zstd&secret-key=/etc/package-signing-keys/secret{url_options}"
    return f"nix copy --to {shlex.quote(f'{get_binary_cache_url()}&{options}')}"


def get_upload_command() -> str:
    return create_copy_command()


def restart_cache_and_database() -> None:
    pass


def get_binary_cache_url() -> str:
    return str(client.succeed("cat /etc/binary-cache-url"))


def nix_signing_public_key() -> str:
    return str(server.succeed("cat /etc/package-signing-keys/public"))


def configure_cache_retention() -> None:
    raise ToolFailure("Nix can't delete packages from an S3 cache.")


def delete_unused_cache_packages(used_packages: list[str]) -> None:
    configure_cache_retention()


def upload_with_build_data(output: str, derivation: str | None = None) -> None:
    copy = create_copy_command("&write-nar-listing=true&index-debug-info=true")
    upload = f"{copy} {output}"
    if derivation:
        copy_log = f"nix store copy-log --to {shlex.quote(get_binary_cache_url())} {derivation}"
        upload = f"{copy} '{derivation}^*' && {copy_log}"
    run_client_command_with_timeout(upload, UPLOAD_TIMEOUT_SECONDS)


def protect_package_from_deletion(store_path: str) -> None:
    configure_cache_retention()
