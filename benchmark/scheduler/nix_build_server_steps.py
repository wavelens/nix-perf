# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

PACKAGE_BUILD_COMMAND_PREFIX = "nix build"


def wait_until_commits_are_queued(repository_names: list[str]) -> None:
    for name in repository_names:
        unit = f"nix-perf-build-{name}.service"
        server.wait_until_succeeds(f"journalctl --unit={unit} | grep 'derivations will be built' > /dev/null")


def count_waiting_packages() -> int:
    planned = server.succeed(f"grep --extended-regexp 'these [0-9]+ derivations will be built' {FAILED_BUILD_LOG_PATH}")
    failing_packages = len(REPOSITORY_NAMES)
    return int(planned.split()[1]) - failing_packages


def enable_local_builds_and_wait_for_ci() -> None:
    server.succeed("/run/current-system/specialisation/server-builds-packages/bin/switch-to-configuration test")


def build_log_command(derivation: str) -> str:
    return f"nix log {derivation}"


def check_packages_listed(store_paths: list[str]) -> None:
    server.succeed(f"nix-store --check-validity {shlex.join(store_paths)}")


def verify_delivered_package(store_path: str) -> None:
    server.succeed(f"nix-store --verify-path {store_path}")
