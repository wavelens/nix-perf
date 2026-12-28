# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EVALUATION_TIMEOUT_SECONDS = 3600
COMMIT_ROUNDS = 3
PROGRAM_START_REPOSITORY = "program-start"
METRICS_WRITING_NEW_DRV_FILES = {"first_eval_seconds", "eval_seconds_part_of_graph_known"}
[MEASURED_REPOSITORY] = [name for name in REPOSITORY_NAMES if name != PROGRAM_START_REPOSITORY]


def count_known_derivations() -> int:
    return int(client.succeed("nix path-info --all | grep --count '\\.drv$' || true"))


def check_all_job_derivations_reported() -> None:
    list_reported = last_reported_drv_store_paths_command(MEASURED_REPOSITORY)
    if list_reported is None:
        return
    unreported = client.succeed(
        f"({list_reported} || true) | sort --unique > /tmp/reported-derivations",
        "sort --unique /tmp/expected-derivations | comm -23 - /tmp/reported-derivations > /tmp/unreported-derivations",
        "sed --quiet '1p;$=' /tmp/unreported-derivations",
    ).split()
    assert not unreported, f"The tool didn't report {unreported[-1]} .drv files, for example {unreported[0]}."


def evaluate_and_save_time(metric: str, seconds: dict[str, list[float]]) -> None:
    sync_and_wait_for_vms_idle(machines_qemu)
    known_derivations = count_known_derivations()
    start = time.monotonic()
    evaluate_all_flake_jobs_cached(MEASURED_REPOSITORY, EVALUATION_TIMEOUT_SECONDS)
    seconds[metric].append(time.monotonic() - start)
    new_derivations = count_known_derivations() - known_derivations
    print(f"{metric}: {seconds[metric][-1]:.3f}, .drv files before: {known_derivations}, new: {new_derivations}")
    assert (new_derivations > 0) == (metric in METRICS_WRITING_NEW_DRV_FILES), (
        f"The tool wrote {new_derivations} new .drv files for {metric}."
    )
    check_all_job_derivations_exist(MEASURED_REPOSITORY)
    check_all_job_derivations_reported()


def prepare(selected_input: str) -> None:
    repository = f"{REPOSITORIES_DIRECTORY}/{PROGRAM_START_REPOSITORY}"
    client.succeed(
        f"git -C {repository} rm -r --quiet -- . ':!flake.nix' ':!benchmark.json'",
    )
    lock_flake_repositories()
    for name in REPOSITORY_NAMES:
        write_job_attribute_file(name)
    # Nix copied the last commit to its store to read the job names. The measured commit must be new.
    commit_new_input(MEASURED_REPOSITORY, ["input"])
    client.succeed(f"git -C {REPOSITORIES_DIRECTORY}/{MEASURED_REPOSITORY} gc --quiet")
    wait_until_service_ready()
    evaluate_all_flake_jobs_cached(PROGRAM_START_REPOSITORY, EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {
        "first_eval_seconds": [],
        "eval_seconds_part_of_graph_known": [],
        "eval_seconds_whole_graph_known": [],
        "same_commit_eval_seconds": [],
    }
    evaluate_and_save_time("first_eval_seconds", seconds)
    for _ in range(COMMIT_ROUNDS):
        commit_new_input(MEASURED_REPOSITORY, ["input"])
        evaluate_and_save_time("eval_seconds_part_of_graph_known", seconds)
        commit_new_input(MEASURED_REPOSITORY, ["shared_input"])
        evaluate_and_save_time("eval_seconds_whole_graph_known", seconds)
        evaluate_and_save_time("same_commit_eval_seconds", seconds)
    for metric, values in seconds.items():
        save_metric_value(metric, statistics.median(values))


def check(selected_input: str) -> None:
    pass
