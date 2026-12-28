# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

DERIVATION_LIST_PATH = "/run/derivations-to-build"
FAILED_BUILD_LOG_PATH = "/run/failed-build-log"
nix_builds: list[dict[str, Any]] = []


def wait_for_ci_and_builder() -> None:
    server.wait_for_unit("nix-daemon.socket")
    for builder in running_vms_for_machine_name("builder"):
        server.wait_until_succeeds(f"nix store info --store 'ssh-ng://root@{builder.name}?ssh-key=/etc/builder-ssh-key'")


def set_builder_builds_enabled(enabled: bool) -> None:
    pass


def queue_all_builds() -> None:
    server.succeed(f"rm -f {DERIVATION_LIST_PATH}")
    for url in FLAKE_URLS.values():
        jobs = f'builtins.attrValues (builtins.getFlake "{url}").hydraJobs'
        derivations = shlex.quote(f'builtins.concatStringsSep "\\n" (map (job: "${{job.drvPath}}^*") ({jobs}))')
        server.succeed(
            f"nix eval --impure --raw --expr {derivations} >> {DERIVATION_LIST_PATH}",
            f"echo >> {DERIVATION_LIST_PATH}",
        )


def build_evaluated_flakes() -> None:
    nix_builds[:] = json.loads(server.succeed(f"nix build --no-link --json --stdin < {DERIVATION_LIST_PATH}"))


def release_and_wait_for_failures() -> None:
    server.fail(f"nix build --no-link --keep-going --stdin < {DERIVATION_LIST_PATH} > {FAILED_BUILD_LOG_PATH} 2>&1")


def count_waiting_packages() -> int:
    planned = server.succeed(f"grep --extended-regexp 'these [0-9]+ derivations will be built' {FAILED_BUILD_LOG_PATH}")
    failing_packages = len(REPOSITORY_NAMES)
    return int(planned.split()[1]) - failing_packages


def count_successful_builds() -> int:
    return len(nix_builds)


def enable_local_builds_and_wait_for_ci() -> None:
    server.succeed("/run/current-system/specialisation/server-builds-packages/bin/switch-to-configuration test")


def build_command(repository_name: str) -> str:
    packages = shlex.quote(f'(builtins.getFlake "{FLAKE_URLS[repository_name]}").hydraJobs')
    return f"nix build --impure --no-link --expr {packages}"


def start_flake_build(repository_name: str) -> None:
    start_build_service(repository_name, build_command(repository_name))


def wait_until_commits_are_queued(repository_names: list[str]) -> None:
    for name in repository_names:
        unit = f"nix-perf-build-{name}.service"
        server.wait_until_succeeds(f"journalctl --unit={unit} | grep 'derivations will be built' > /dev/null")


def continue_flake_build_after_server_restart(repository_name: str) -> None:
    start_flake_build(repository_name)


def evaluate_and_build_flake(repository_name: str, timeout_seconds: int) -> None:
    server.succeed(f"nix flake prefetch --refresh {FLAKE_URLS[repository_name]}")
    command = f"{build_command(repository_name)} 2>&1"
    status, output = server.execute(command, timeout=dt.timedelta(seconds=timeout_seconds))
    if status != 0:
        raise ToolFailure(output or f"exit status {status}")


def build_log_command(derivation: str) -> str:
    return f"nix log {derivation}"


def check_package_listed(store_path: str) -> None:
    server.succeed(f"nix-store --check-validity {store_path}")


def verify_delivered_package(store_path: str) -> None:
    server.succeed(f"nix-store --verify-path {store_path}")
