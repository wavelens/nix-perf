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


def wait_for_ci_and_builder() -> None:
    server.wait_for_unit("hydra-admin-user.service")
    server.wait_for_unit("hydra-queue-runner.service")
    server.wait_for_open_port(3000)
    server.wait_for_open_port(8080, addr="::1")
    call_hydra("/login", "POST", {"username": "admin", "password": "admin"})
    wait_for_condition(
        lambda: (
            len(json.loads(server.succeed("curl --fail --silent http://[::1]:8080/status/machines"))["machines"])
            == len(running_vms_for_machine_name("builder"))
        )
    )
    call_hydra("/project/benchmark", "PUT", {"displayname": "benchmark", "enabled": "1", "visible": "1"})
    for name, url in FLAKE_URLS.items():
        jobset = {"type": 1, "flake": url, "enabled": "1", "visible": "1", "checkinterval": "0", "keepnr": "1"}
        call_hydra(f"/jobset/benchmark/{name}", "PUT", jobset)


def build_flake_jobs() -> None:
    call_hydra(f"/api/push?jobsets={','.join(f'benchmark:{name}' for name in REPOSITORY_NAMES)}", "POST")

    def finished_jobsets() -> list[dict[str, Any]] | None:
        statuses = read_jobset_statuses()
        has_finished = all(status["nrtotal"] > 0 and status["nrscheduled"] == 0 for status in statuses)
        return statuses if has_finished or any(map(has_error, statuses)) else None

    for status in wait_for_condition(finished_jobsets):
        assert status["nrfailed"] == 0 and not has_error(status), f"Hydra reported a failure: {status}"


def count_successful_builds() -> int:
    return sum(status["nrsucceeded"] for status in read_jobset_statuses())
