# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

gradient_evaluations: list[str] = []


def wait_for_ci_and_builder() -> None:
    wait_for_connected_workers(1 + len(running_vms_for_machine_name("builder")))


def set_builder_builds_enabled(enabled: bool) -> None:
    if enabled:
        call_gradient("/admin/workers", "PATCH", {"draining": False})
        return
    for worker in call_gradient("/admin/workers"):
        if worker.get("live") and worker["live"]["capabilities"]["build"]:
            call_gradient(f"/admin/workers/{worker['worker_id']}", "PATCH", {"draining": True})

    def has_drained_all_builders() -> bool:
        live = [worker["live"] for worker in call_gradient("/admin/workers") if worker.get("live")]
        return all(worker["draining"] for worker in live if worker["capabilities"]["build"])

    wait_for_condition(has_drained_all_builders)


def wait_for_all_evaluations(has_reached_status: Callable[[dict[str, Any]], bool]) -> None:
    remaining = list(gradient_evaluations)

    def have_all_reached_status() -> bool:
        while remaining:
            details = call_gradient(f"/evals/{remaining[0]}")
            assert details["status"] not in ("Failed", "Aborted"), f"The Gradient evaluation failed: {details['error']}"
            if not has_reached_status(details):
                return False
            remaining.pop(0)
        return True

    wait_for_condition(have_all_reached_status)


def queue_all_builds() -> None:
    gradient_evaluations[:] = [start_evaluation(name) for name in REPOSITORY_NAMES]
    wait_for_all_evaluations(lambda details: details["phase_started_at"]["building"] is not None)

    startable_builds_not_queued = (
        "SELECT count(*) FROM derivation_build WHERE blocking_deps = 0 AND NOT cache_available AND queued_at IS NULL"
    )
    query = f"runuser -u postgres -- psql --tuples-only --no-align gradient --command '{startable_builds_not_queued}'"
    wait_for_condition(lambda: int(server.succeed(query)) == 0)


def build_evaluated_flakes() -> None:
    set_builder_builds_enabled(True)
    wait_for_all_evaluations(lambda details: details["status"] == "Completed")


def release_and_wait_for_failures() -> None:
    set_builder_builds_enabled(True)

    def all_evaluations_ended() -> bool:
        return all(
            call_gradient(f"/tasks/benchmark/{name}/evaluations?evaluation_ids={evaluation}&status=terminal")
            for name, evaluation in zip(REPOSITORY_NAMES, gradient_evaluations, strict=True)
        )

    wait_for_condition(all_evaluations_ended, longest_pause_seconds=0.2)


def count_builds_with_status(status: str) -> int:
    builds = [
        build
        for evaluation in gradient_evaluations
        for build in call_gradient(f"/evals/{evaluation}/builds")["builds"]
    ]
    return sum(build["status"] == status for build in builds)


def count_waiting_packages() -> int:
    return count_builds_with_status("DependencyFailed")


def count_successful_builds() -> int:
    return count_builds_with_status("Completed")


def enable_local_builds_and_wait_for_ci() -> None:
    set_builder_builds_enabled(False)
    server.succeed("/run/current-system/specialisation/server-builds-packages/bin/switch-to-configuration test")
    wait_for_ci_and_builder()

    def has_server_worker_for_builds() -> bool:
        live = [worker["live"] for worker in call_gradient("/admin/workers") if worker.get("live")]
        return any(worker["capabilities"]["build"] and not worker["draining"] for worker in live)

    wait_for_condition(has_server_worker_for_builds)


def start_flake_build(repository_name: str) -> None:
    start_evaluation(repository_name)


def evaluate_and_build_flake(repository_name: str, timeout_seconds: int) -> None:
    gradient_evaluations[:] = [evaluate_repository(repository_name, timeout_seconds)]


def build_log_command(derivation: str) -> str:
    [evaluation] = gradient_evaluations
    builds = call_gradient(f"/evals/{evaluation}/builds")["builds"]
    [build] = [build["id"] for build in builds if build["name"] == Path(derivation).name]
    headers = ["--header", "Accept: text/plain", "--header", f"Authorization: Bearer {gradient_session['token']}"]
    return shlex.join(["curl", "--fail", "--silent", *headers, f"{GRADIENT_URL}/builds/{build}/log"])


def check_package_listed(store_path: str) -> None:
    client.succeed(f"nix path-info --store http://server/cache/main {store_path}")


def verify_delivered_package(store_path: str) -> None:
    download = ["nix", "copy", "--from", "http://server/cache/main", "--to", "/root/delivered-packages", store_path]
    client.succeed(shlex.join([*download, "--option", "trusted-public-keys", call_gradient("/caches/main/public-key")]))
