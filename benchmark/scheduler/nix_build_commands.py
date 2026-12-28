# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

DERIVATION_LIST_PATH = "/run/derivations-to-build"
FAILED_BUILD_LOG_PATH = "/run/failed-build-log"
nix_builds: list[dict[str, Any]] = []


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
    command = f"{PACKAGE_BUILD_COMMAND_PREFIX} --no-link --json --stdin < {DERIVATION_LIST_PATH}"
    nix_builds[:] = json.loads(server.succeed(command))


def release_and_wait_for_failures() -> None:
    command = f"{PACKAGE_BUILD_COMMAND_PREFIX} --no-link --keep-going --stdin < {DERIVATION_LIST_PATH}"
    server.fail(f"{command} > {FAILED_BUILD_LOG_PATH} 2>&1")


def count_successful_builds() -> int:
    return len(nix_builds)


def build_command(repository_name: str) -> str:
    packages = shlex.quote(f'(builtins.getFlake "{FLAKE_URLS[repository_name]}").hydraJobs')
    return f"{PACKAGE_BUILD_COMMAND_PREFIX} --impure --no-link --expr {packages}"


def start_flake_build(repository_name: str) -> None:
    start_build_service(repository_name, build_command(repository_name))


def continue_flake_build_after_server_restart(repository_name: str) -> None:
    wait_for_ci_and_builder()
    start_flake_build(repository_name)


def evaluate_and_build_flake(repository_name: str, timeout_seconds: int) -> None:
    server.succeed(f"nix flake prefetch --refresh {FLAKE_URLS[repository_name]}")
    command = f"{build_command(repository_name)} 2>&1"
    status, output = server.execute(command, timeout=dt.timedelta(seconds=timeout_seconds))
    if status != 0:
        raise ToolFailure(output or f"exit status {status}")
