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


def queue_all_builds() -> None:
    for worker in call_gradient("/admin/workers"):
        if worker.get("live") and worker["live"]["capabilities"]["build"]:
            call_gradient(f"/admin/workers/{worker['worker_id']}", "PATCH", {"draining": True})

    def has_drained_all_builders() -> bool:
        live = [worker["live"] for worker in call_gradient("/admin/workers") if worker.get("live")]
        return all(worker["draining"] for worker in live if worker["capabilities"]["build"])

    wait_for_condition(has_drained_all_builders)
    gradient_evaluations[:] = [
        call_gradient(f"/tasks/benchmark/{name}/evaluate", "POST", {})["id"] for name in REPOSITORY_NAMES
    ]

    for evaluation in gradient_evaluations:

        def has_evaluated(evaluation: str = evaluation) -> bool:
            details = call_gradient(f"/evals/{evaluation}")
            assert details["status"] not in ("Failed", "Aborted"), f"The Gradient evaluation failed: {details['error']}"
            return details["phase_started_at"]["building"] is not None

        wait_for_condition(has_evaluated)

    startable_builds_not_queued = (
        "SELECT count(*) FROM derivation_build WHERE blocking_deps = 0 AND NOT cache_available AND queued_at IS NULL"
    )
    query = f"runuser -u postgres -- psql --tuples-only --no-align gradient --command '{startable_builds_not_queued}'"
    wait_for_condition(lambda: int(server.succeed(query)) == 0)


def build_evaluated_flakes() -> None:
    call_gradient("/admin/workers", "PATCH", {"draining": False})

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
