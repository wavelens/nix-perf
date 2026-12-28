# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

PACKAGE_STORE_MACHINE_KIND = "builder"
SUPPORTS_CUSTOM_SYSTEM_FEATURES = True
MIN_ACTIVE_BUILD_SLOT_SHARE = 1


def wait_for_ci_and_builder() -> None:
    server.wait_for_unit("nix-daemon.socket")
    for builder in running_vms_for_machine_name("builder"):
        server.wait_until_succeeds(f"nix store info --store 'ssh-ng://root@{builder.name}?ssh-key=/etc/builder-ssh-key'")


def continue_flake_build_after_server_restart(repository_name: str) -> None:
    start_flake_build(repository_name)
