# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

GRADIENT_URL = "http://server/api/v1"

gradient_session: dict[str, str] = {}
request_quota_until = 0.0


def call_gradient(path: str, method: str = "GET", body: Any = None) -> Any:
    global request_quota_until
    # Gradient allows a user 150 requests at once and then 5 per second.
    request_quota_until = max(request_quota_until, time.monotonic() - 20) + 0.2
    time.sleep(max(0, request_quota_until - time.monotonic()))
    headers = {"Authorization": f"Bearer {gradient_session['token']}"} if gradient_session else {}
    return call_api_from_vm(GRADIENT_URL + path, method, body, headers)["message"]


def wait_for_connected_workers(worker_count: int) -> None:
    [server_vm] = [vm for vm in machines_qemu if vm.name == "server"] or [client]
    server_vm.wait_for_unit("gradient-server.service")
    server_vm.wait_for_open_port(80)
    login = {"loginname": "admin", "password": "admin_password", "remember_me": True}
    gradient_session["token"] = call_gradient("/auth/basic/login", "POST", login)

    def has_all_workers() -> bool:
        workers = call_gradient("/projects/benchmark/workers")
        return sum(bool(worker.get("live")) for worker in workers) == worker_count

    wait_for_condition(has_all_workers)


def start_evaluation(repository_name: str) -> str:
    evaluation: str = call_gradient(f"/tasks/benchmark/{repository_name}/evaluate", "POST", {})["id"]
    return evaluation


def evaluate_repository(repository_name: str, timeout_seconds: float) -> str:
    evaluation = start_evaluation(repository_name)

    finished_evaluation = f"/tasks/benchmark/{repository_name}/evaluations?evaluation_ids={evaluation}&status=terminal"
    try:
        [summary] = wait_for_condition(lambda: call_gradient(finished_evaluation), timeout_seconds)
    except TimeoutError as error:
        call_gradient(f"/evals/{evaluation}", "POST", {"method": "abort"})
        raise ToolFailure(f"The Gradient evaluation had {error}.") from error
    if summary["status"] != "Completed":
        details = call_gradient(f"/evals/{evaluation}")
        messages = [message["message"] for message in call_gradient(f"/evals/{evaluation}/messages")]
        logs = [
            call_gradient(f"/builds/{build['id']}/log?format=plain")
            for build in call_gradient(f"/evals/{evaluation}/builds")["builds"]
            if build["status"].startswith("Failed")
        ]
        reason = "\n".join([*messages, *logs]) or details["error"]
        raise ToolFailure(f"The Gradient evaluation ended with the status {details['status']}: {reason}")
    return evaluation
