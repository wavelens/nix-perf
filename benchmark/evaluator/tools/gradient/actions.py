# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

started_evaluations: dict[str, str] = {}


def wait_until_service_ready() -> None:
    wait_for_connected_workers(1)


def evaluate_flake(repository_name: str, timeout_seconds: float) -> None:
    started_evaluations[repository_name] = start_evaluation(repository_name)
    wait_until_evaluation_succeeds(repository_name, started_evaluations[repository_name], timeout_seconds)


def evaluate_flakes(repository_names: list[str], at_once: bool, timeout_seconds: float) -> None:
    end = time.monotonic() + timeout_seconds
    for names in [repository_names] if at_once else [[name] for name in repository_names]:
        for name in names:
            started_evaluations[name] = start_evaluation(name)
        for name in names:
            wait_until_evaluation_succeeds(name, started_evaluations[name], end - time.monotonic())


def evaluate_all_flake_jobs(repository_name: str, timeout_seconds: float) -> None:
    evaluate_flake(repository_name, timeout_seconds)


def evaluate_all_flake_jobs_cached(repository_name: str, timeout_seconds: float) -> None:
    evaluate_flake(repository_name, timeout_seconds)


def last_reported_drv_store_paths_command(repository_name: str) -> str | None:
    drv_files = (
        "SELECT '/nix/store/' || derivation.hash || '-' || derivation.name || '.drv' FROM entry_point"
        " JOIN derivation ON derivation.id = entry_point.derivation"
        f" WHERE entry_point.evaluation = '{started_evaluations[repository_name]}'"
    )
    psql = "runuser -u postgres -- psql --tuples-only --no-align gradient"
    return f"{psql} --command {shlex.quote(drv_files)}"
