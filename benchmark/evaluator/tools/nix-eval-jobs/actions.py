# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

def wait_until_service_ready() -> None:
    pass


def evaluate_flake(repository_name: str, timeout_seconds: float) -> None:
    address = f"{get_flake_address(repository_name)}#hydraJobs"
    options = f'--workers $(nproc) --max-memory-size $((32768 / $(nproc))) --flake "{address}"'
    evaluate_flake_as_user(f"nix-eval-jobs {options}", timeout_seconds)


def evaluate_all_flake_jobs(repository_name: str, timeout_seconds: float) -> None:
    evaluate_flake(repository_name, timeout_seconds)


def evaluate_all_flake_jobs_cached(repository_name: str, timeout_seconds: float) -> None:
    evaluate_all_flake_jobs(repository_name, timeout_seconds)


def last_reported_drv_store_paths_command(repository_name: str) -> str | None:
    return EXTRACT_DRV_PATHS_COMMAND
