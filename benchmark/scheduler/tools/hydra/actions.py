# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

HYDRA_URL = "http://server:3000"


def call_hydra(path: str, method: str = "GET", body: Any = None) -> Any:
    return call_api_from_vm(HYDRA_URL + path, method, body, {"Referer": HYDRA_URL})


def read_jobset_statuses() -> list[dict[str, Any]]:
    statuses: list[dict[str, Any]] = call_hydra("/api/jobsets?project=benchmark")
    return statuses


def has_error(status: dict[str, Any]) -> bool:
    return bool(status["haserrormsg"] or status["fetcherrormsg"])


def read_queue_runner_status() -> dict[str, Any]:
    status: dict[str, Any] = json.loads(server.succeed("curl --fail --silent http://[::1]:8080/status"))["queueRunner"]
    return status


def wait_for_ci_and_builder() -> None:
    server.wait_for_unit("hydra-admin-user.service")
    server.wait_for_unit("hydra-queue-runner.service")
    server.wait_for_open_port(3000)
    server.wait_for_open_port(8080, addr="::1")
    call_hydra("/login", "POST", {"username": "admin", "password": "admin"})
    call_hydra("/project/benchmark", "PUT", {"displayname": "benchmark", "enabled": "1", "visible": "1"})
    for name, url in FLAKE_URLS.items():
        jobset = {"type": 1, "flake": url, "enabled": "1", "visible": "1", "checkinterval": "0", "keepnr": "1"}
        call_hydra(f"/jobset/benchmark/{name}", "PUT", jobset)


def queue_all_builds() -> None:
    call_hydra(f"/api/push?jobsets={','.join(f'benchmark:{name}' for name in REPOSITORY_NAMES)}", "POST")

    def evaluated_jobsets() -> list[dict[str, Any]] | None:
        statuses = read_jobset_statuses()
        return statuses if all(status["nrtotal"] > 0 or has_error(status) for status in statuses) else None

    statuses = wait_for_condition(evaluated_jobsets)
    assert not any(map(has_error, statuses)), f"Hydra reported a failure: {statuses}"
    queued_builds = sum(status["nrscheduled"] for status in statuses)

    def has_loaded_all_builds() -> bool:
        status = read_queue_runner_status()
        has_finished_loading = status["queueChecksStarted"] == status["queueChecksFinished"]
        return has_finished_loading and status["buildCount"] == queued_builds

    wait_for_condition(has_loaded_all_builds)


def build_evaluated_flakes() -> None:
    for builder in running_vms_for_machine_name("builder"):
        builder.succeed("systemctl start --no-block hydra-builder.service")

    def finished_jobsets() -> list[dict[str, Any]] | None:
        statuses = read_jobset_statuses()
        has_finished = all(status["nrtotal"] > 0 and status["nrscheduled"] == 0 for status in statuses)
        return statuses if has_finished or any(map(has_error, statuses)) else None

    for status in wait_for_condition(finished_jobsets):
        assert status["nrfailed"] == 0 and not has_error(status), f"Hydra reported a failure: {status}"


def count_successful_builds() -> int:
    return sum(status["nrsucceeded"] for status in read_jobset_statuses())
