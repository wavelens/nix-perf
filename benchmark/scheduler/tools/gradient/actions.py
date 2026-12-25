# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

GRADIENT_URL = "http://server/api/v1"

gradient_session: dict[str, str] = {}
gradient_evaluations: list[str] = []


def call_gradient(path: str, method: str = "GET", body: Any = None) -> Any:
    headers = {"Authorization": f"Bearer {gradient_session['token']}"} if gradient_session else {}
    return call_api_from_vm(GRADIENT_URL + path, method, body, headers)["message"]


def wait_for_ci_and_builder() -> None:
    server.wait_for_unit("gradient-server.service")
    server.wait_for_open_port(80)
    login = {"loginname": "admin", "password": "admin_password", "remember_me": True}
    gradient_session["token"] = call_gradient("/auth/basic/login", "POST", login)
    expected_workers = 1 + len(running_vms_for_machine_name("builder"))

    def has_all_workers() -> bool:
        workers = call_gradient("/projects/benchmark/workers")
        return sum(bool(worker.get("live")) for worker in workers) == expected_workers

    wait_for_condition(has_all_workers)


def build_flake_jobs() -> None:
    gradient_evaluations[:] = [
        call_gradient(f"/tasks/benchmark/{name}/evaluate", "POST", {})["id"] for name in REPOSITORY_NAMES
    ]

    for evaluation in gradient_evaluations:

        def finished_status(evaluation: str = evaluation) -> str | None:
            status = call_gradient(f"/evals/{evaluation}")["status"]
            return status if status in ("Completed", "Failed", "Aborted") else None

        status = wait_for_condition(finished_status)
        assert status == "Completed", f"The Gradient evaluation ended with the status {status}"


def count_successful_builds() -> int:
    builds = [
        build
        for evaluation in gradient_evaluations
        for build in call_gradient(f"/evals/{evaluation}/builds")["builds"]
    ]
    return sum(build["status"] == "Completed" for build in builds)
