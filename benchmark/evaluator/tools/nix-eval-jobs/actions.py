# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

def wait_until_service_ready() -> None:
    pass


def evaluate_flake(repository_name: str, timeout_seconds: float) -> None:
    command = f'nix-eval-jobs --workers $(nproc) --flake "{get_flake_address(repository_name)}#hydraJobs"'
    evaluate_flake_as_user(command, timeout_seconds)


def evaluate_all_flake_jobs(repository_name: str, timeout_seconds: float) -> None:
    evaluate_flake(repository_name, timeout_seconds)


def evaluate_all_flake_jobs_cached(repository_name: str, timeout_seconds: float) -> None:
    evaluate_all_flake_jobs(repository_name, timeout_seconds)


def last_reported_drv_store_paths_command(repository_name: str) -> str | None:
    return EXTRACT_DRV_PATHS_COMMAND
