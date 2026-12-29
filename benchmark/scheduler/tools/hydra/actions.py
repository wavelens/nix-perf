# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

PACKAGE_STORE_MACHINE_KIND = "builder"
SUPPORTS_CUSTOM_SYSTEM_FEATURES = True
MIN_ACTIVE_BUILD_SLOT_SHARE = 1
HYDRA_URL = "http://server:3000"
previous_check_times: dict[str, int | None] = {}


def call_hydra(path: str, method: str = "GET", body: Any = None) -> Any:
    return call_api_from_vm(HYDRA_URL + path, method, body, {"Referer": HYDRA_URL})


def read_jobset_statuses() -> list[dict[str, Any]]:
    statuses: list[dict[str, Any]] = call_hydra("/api/jobsets?project=benchmark")
    return statuses


def has_error(status: dict[str, Any]) -> bool:
    return bool(status["haserrormsg"] or status["fetcherrormsg"])


def has_finished_new_commit(status: dict[str, Any]) -> bool:
    if status["lastcheckedtime"] == previous_check_times[status["name"]]:
        return False
    return has_error(status) or (status["nrtotal"] > 0 and status["nrscheduled"] == 0)


def read_queue_runner_status(path: str = "") -> dict[str, Any]:
    status: dict[str, Any] = json.loads(server.succeed(f"curl --fail --silent http://[::1]:8080/status{path}"))
    return status


def wait_for_connected_builders() -> None:
    server.wait_for_unit("hydra-queue-runner.service")
    server.wait_for_open_port(8080, addr="::1")
    builder_count = len(running_vms_for_machine_name("builder"))
    wait_for_condition(lambda: read_queue_runner_status("/machines")["machinesCount"] == builder_count)


def wait_for_ci_and_builder() -> None:
    server.wait_for_unit("hydra-admin-user.service")
    server.wait_for_open_port(3000)
    wait_for_connected_builders()
    call_hydra("/login", "POST", {"username": "admin", "password": "admin"})
    call_hydra("/project/benchmark", "PUT", {"displayname": "benchmark", "enabled": "1", "visible": "1"})
    for name, url in FLAKE_URLS.items():
        jobset = {"type": 1, "flake": url, "enabled": "1", "visible": "1", "checkinterval": "0", "keepnr": "1"}
        call_hydra(f"/jobset/benchmark/{name}", "PUT", jobset)


def set_builder_builds_enabled(enabled: bool) -> None:
    mode = "Static" if enabled else "Dynamic"
    server.succeed(
        f"sed --in-place 's/^machineFreeFn = .*/machineFreeFn = \"{mode}\"/' /etc/hydra/queue-runner.toml",
        "systemctl reload hydra-queue-runner.service",
    )


def wait_until_commits_are_queued(repository_names: list[str]) -> None:
    def evaluated_jobsets() -> list[dict[str, Any]] | None:
        statuses = [status for status in read_jobset_statuses() if status["name"] in repository_names]
        has_finished = all(
            status["lastcheckedtime"] != previous_check_times[status["name"]]
            and (status["nrtotal"] > 0 or has_error(status))
            for status in statuses
        )
        return statuses if has_finished else None

    statuses = wait_for_condition(evaluated_jobsets)
    assert not any(map(has_error, statuses)), f"Hydra reported a failure: {statuses}"

    def has_loaded_all_builds() -> bool:
        status = read_queue_runner_status()["queueRunner"]
        has_finished_loading = status["queueChecksStarted"] == status["queueChecksFinished"]
        unfinished_builds = sum(
            status["nrscheduled"] for status in read_jobset_statuses() if status["name"] in repository_names
        )
        return has_finished_loading and status["buildCount"] == unfinished_builds

    wait_for_condition(has_loaded_all_builds)


def start_flake_builds(repository_names: list[str]) -> None:
    check_times = {status["name"]: status["lastcheckedtime"] for status in read_jobset_statuses()}
    previous_check_times.update({name: check_times[name] for name in repository_names})
    call_hydra(f"/api/push?jobsets={','.join(f'benchmark:{name}' for name in repository_names)}", "POST")


def queue_all_builds() -> None:
    start_flake_builds(REPOSITORY_NAMES)
    wait_until_commits_are_queued(REPOSITORY_NAMES)


def wait_until_commits_succeed(repository_names: list[str]) -> None:
    def finished_jobsets() -> list[dict[str, Any]] | None:
        statuses = [status for status in read_jobset_statuses() if status["name"] in repository_names]
        has_finished = all(map(has_finished_new_commit, statuses))
        return statuses if has_finished or any(map(has_error, statuses)) else None

    for status in wait_for_condition(finished_jobsets):
        assert status["nrfailed"] == 0 and not has_error(status), f"Hydra reported a failure: {status}"


def build_evaluated_flakes() -> None:
    set_builder_builds_enabled(True)
    wait_until_commits_succeed(REPOSITORY_NAMES)


def release_and_wait_for_failures() -> None:
    set_builder_builds_enabled(True)
    wait_for_condition(
        lambda: all(status["nrscheduled"] == 0 for status in read_jobset_statuses()), longest_pause_seconds=0.2
    )


def count_waiting_packages() -> int:
    return sum(status["nrfailed"] for status in read_jobset_statuses())


def count_successful_builds() -> int:
    return sum(status["nrsucceeded"] for status in read_jobset_statuses())


def enable_local_builds_and_wait_for_ci() -> None:
    server.succeed("/run/current-system/specialisation/server-builds-packages/bin/switch-to-configuration test")
    wait_for_connected_builders()


def start_flake_build(repository_name: str) -> None:
    start_flake_builds([repository_name])


def get_cancel_function(repository_names: list[str]) -> Callable[[], Any]:
    evaluations = [call_hydra(f"/jobset/benchmark/{name}/evals")["evals"][0]["id"] for name in repository_names]
    urls = [f"{HYDRA_URL}/eval/{evaluation}/cancel" for evaluation in evaluations]
    request = curl_args_for_request("POST", None, {"Referer": HYDRA_URL})
    command = shlex.join([*request, "--parallel", "--parallel-immediate", "--fail-early", *urls])
    return lambda: client.succeed(f"{command} > /dev/null")


def continue_flake_build_after_server_restart(repository_name: str) -> None:
    pass


def evaluate_and_build_flake(repository_name: str, timeout_seconds: int) -> None:
    def read_jobset_status() -> dict[str, Any]:
        [status] = [status for status in read_jobset_statuses() if status["name"] == repository_name]
        return status

    start_flake_build(repository_name)

    def finished_jobset_status() -> dict[str, Any] | None:
        status = read_jobset_status()
        return status if has_finished_new_commit(status) else None

    try:
        status = wait_for_condition(finished_jobset_status, timeout_seconds)
    except TimeoutError as error:
        raise ToolFailure(f"Hydra had {error}.") from error
    if has_error(status):
        jobset = call_hydra(f"/jobset/benchmark/{repository_name}")
        raise ToolFailure(jobset["errormsg"] or jobset["fetcherrormsg"])
    if status["nrfailed"] > 0:
        builds = call_hydra(f"/api/latestbuilds?nr=100&project=benchmark&jobset={repository_name}")
        failed_builds = [build for build in builds if build["buildstatus"] != 0]
        raise ToolFailure(f"Hydra reported a failure: {failed_builds}")


def build_log_command(derivation: str) -> str:
    return f"curl --fail --silent --location {HYDRA_URL}/log/{Path(derivation).name}"


def check_packages_listed(store_paths: list[str]) -> None:
    server.succeed(f"nix-store --check-validity {shlex.join(store_paths)}")


def verify_delivered_package(store_path: str) -> None:
    server.succeed(f"nix-store --verify-path {store_path}")
