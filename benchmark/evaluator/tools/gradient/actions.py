# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

finished_evaluations: dict[str, str] = {}


def wait_until_service_ready() -> None:
    wait_for_connected_workers(1)


def evaluate_flake(repository_name: str, timeout_seconds: float) -> None:
    finished_evaluations[repository_name] = evaluate_repository(repository_name, timeout_seconds)


def evaluate_all_flake_jobs(repository_name: str, timeout_seconds: float) -> None:
    evaluate_flake(repository_name, timeout_seconds)


def evaluate_all_flake_jobs_cached(repository_name: str, timeout_seconds: float) -> None:
    evaluate_flake(repository_name, timeout_seconds)


def last_reported_drv_store_paths_command(repository_name: str) -> str | None:
    drv_files = (
        "SELECT '/nix/store/' || derivation.hash || '-' || derivation.name || '.drv' FROM entry_point"
        " JOIN derivation ON derivation.id = entry_point.derivation"
        f" WHERE entry_point.evaluation = '{finished_evaluations[repository_name]}'"
    )
    psql = "runuser -u postgres -- psql --tuples-only --no-align gradient"
    return f"{psql} --command {shlex.quote(drv_files)}"
