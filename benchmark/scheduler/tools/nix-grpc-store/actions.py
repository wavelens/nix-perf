# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

PACKAGE_STORE_MACHINE_KIND = "builder"
SUPPORTS_CUSTOM_SYSTEM_FEATURES = True
MIN_ACTIVE_BUILD_SLOT_SHARE = 1
NIKS3_CACHE_ADDRESS = "http://server:5751"
PACKAGE_BUILD_COMMAND_PREFIX = 'nix build --store "$(cat /etc/nix-grpc-store-url)" --eval-store auto --no-print-missing'


def wait_for_healthy_builders(addresses: list[str]) -> None:
    def has_connected_all_builders() -> bool:
        clusters = server.succeed("curl --fail --silent http://127.0.0.1:9901/clusters").splitlines()
        return all(any(f"::{address}::health_flags::healthy" in line for line in clusters) for address in addresses)

    server.wait_for_open_port(9901)
    wait_for_condition(has_connected_all_builders)


def wait_for_ci_and_builder() -> None:
    server.wait_for_unit("niks3.service")
    server.wait_for_unit("nix-grpc-daemon.service")
    server.wait_for_unit("envoy.service")
    builders = running_vms_for_machine_name("builder")
    wait_for_healthy_builders([builder.succeed("cat /etc/nix-grpc-builder-address").strip() for builder in builders])


def enable_local_builds_and_wait_for_ci() -> None:
    for builder in running_vms_for_machine_name("builder"):
        builder.succeed("systemctl stop nix-grpc-daemon.service")
    server.succeed("/run/current-system/specialisation/server-builds-packages/bin/switch-to-configuration test")
    wait_for_healthy_builders([server.succeed("cat /etc/nix-grpc-builder-address").strip()])


def wait_until_commits_are_queued(repository_names: list[str]) -> None:
    def has_connected_all_build_commands() -> bool:
        metrics = server.succeed("curl --fail --silent http://127.0.0.1:9464/metrics").splitlines()
        # The scheduler adds this metric when the first build command connects.
        clients = [float(line.split()[1]) for line in metrics if line.startswith("nix_grpc_sched{kind=\"clients\"}")]
        return clients == [len(repository_names)]

    wait_for_condition(has_connected_all_build_commands)


def count_waiting_packages() -> int:
    errors = server.succeed(f"grep '^error: build of ' {FAILED_BUILD_LOG_PATH}").splitlines()
    return sum(error.count(".drv^") for error in errors)


def build_log_command(derivation: str) -> str:
    return f"nix log --store {NIKS3_CACHE_ADDRESS} {derivation}"


def check_packages_listed(store_paths: list[str]) -> None:
    client.succeed(f"nix path-info --refresh --store {NIKS3_CACHE_ADDRESS} {shlex.join(store_paths)}")


def verify_delivered_package(store_path: str) -> None:
    public_key = server.succeed("cat /etc/package-signing-keys/public").strip()
    download = ["nix", "copy", "--from", NIKS3_CACHE_ADDRESS, "--to", "/root/delivered-packages", store_path]
    client.succeed(shlex.join([*download, "--option", "trusted-public-keys", public_key]))


def continue_flake_build_after_server_restart(repository_name: str) -> None:
    wait_for_ci_and_builder()
    start_flake_build(repository_name)
