# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

FIX_OPTIONS = "--workers $(nproc) --no-progress --extra-experimental-features flakes"


def wait_until_service_ready() -> None:
    pass


def evaluate_flake(repository_name: str, timeout_seconds: float) -> None:
    command = f"fix instantiate {FIX_OPTIONS} --flake {get_job_address(repository_name)}"
    evaluate_flake_as_user(command, timeout_seconds)


def evaluate_all_flake_jobs(repository_name: str, timeout_seconds: float) -> None:
    # `fix instantiate` accepts only derivations, not an attribute set of jobs. Like `nix eval`,
    # `fix eval --read-write-mode` writes each .drv file when it reads `drvPath`.
    flake = f'builtins.getFlake \\"{get_flake_address(repository_name)}\\"'
    expression = f'"builtins.mapAttrs (_: job: job.drvPath) ({flake}).hydraJobs"'
    evaluate_flake_as_user(f"fix eval --json --read-write-mode {FIX_OPTIONS} --expr {expression}", timeout_seconds)


def evaluate_all_flake_jobs_cached(repository_name: str, timeout_seconds: float) -> None:
    evaluate_all_flake_jobs(repository_name, timeout_seconds)


def last_reported_drv_store_paths_command(repository_name: str) -> str | None:
    return EXTRACT_DRV_PATHS_COMMAND
