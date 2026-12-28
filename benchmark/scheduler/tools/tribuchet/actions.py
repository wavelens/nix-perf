# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

PACKAGE_STORE_MACHINE_KIND = "server"
SUPPORTS_CUSTOM_SYSTEM_FEATURES = False
MIN_ACTIVE_BUILD_SLOT_SHARE = 0.75


def wait_for_ci_and_builder() -> None:
    server.wait_for_unit("nix-daemon.socket")
    server.wait_for_unit("tribuchet-hub.service")
    builder_count = len(running_vms_for_machine_name("builder"))
    server.wait_until_succeeds(
        "curl --fail --silent http://127.0.0.1:7438/metrics"
        f" | grep '^tribuchet_workers_connected {builder_count}$' > /dev/null"
    )


def continue_flake_build_after_server_restart(repository_name: str) -> None:
    wait_for_ci_and_builder()
    start_flake_build(repository_name)
