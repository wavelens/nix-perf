# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

def wait_until_service_ready() -> None:
    client.wait_until_succeeds("test -S /run/user/$(id -u evaluator)/evix.sock")


def evaluate_flake(repository_name: str, timeout_seconds: float) -> None:
    # The daemon replays results without a check for changes. The commit in the address makes that safe.
    address = f"{get_flake_address(repository_name)}#hydraJobs"
    options = f'--socket /run/user/$(id -u)/evix.sock --workers $(nproc) --flake "{address}"'
    command = f"evix eval --replay {options} || evix eval {options}"
    evaluate_flake_as_user(command, timeout_seconds)


def evaluate_all_flake_jobs(repository_name: str, timeout_seconds: float) -> None:
    evaluate_flake(repository_name, timeout_seconds)


def evaluate_all_flake_jobs_cached(repository_name: str, timeout_seconds: float) -> None:
    evaluate_all_flake_jobs(repository_name, timeout_seconds)


def last_reported_drv_store_paths_command(repository_name: str) -> str | None:
    return EXTRACT_DRV_PATHS_COMMAND
