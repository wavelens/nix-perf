# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EVALUATION_TIMEOUT_SECONDS = 1800
COMMIT_ROUNDS = 3
BYTES_PER_FILE = 4096


def read_file_counts() -> dict[str, Any]:
    counts: dict[str, Any] = json.loads(
        client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/folder_file_counts_and_name_prefix.json")
    )
    return counts


def replace_source_files_and_commit(repository_name: str, password: str) -> None:
    repository = f"{REPOSITORIES_DIRECTORY}/{repository_name}"
    counts = read_file_counts()
    for prefix in (counts["selectedFilePrefix"], "other-"):
        write_random_files_to_repo(
            repository_name, password, counts["folderCount"], counts["filesPerFolder"] // 2, BYTES_PER_FILE, prefix
        )
    commit_new_input(repository_name, ["input"])
    client.succeed(f"git -C {repository} gc --quiet", f"chown -R git:git {repository}")


def time_idle_repository_evaluation(repository_name: str) -> float:
    return measure_evaluation_seconds_on_idle_machine(
        lambda: evaluate_all_flake_jobs_cached(repository_name, EVALUATION_TIMEOUT_SECONDS)
    )


def prepare(selected_input: str) -> None:
    wait_until_service_ready()
    for name in REPOSITORY_NAMES:
        write_job_attribute_file(name)
        evaluate_all_flake_jobs_cached(name, EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    changes = ("all files", "one file", "no file", "same commit")
    seconds: dict[str, dict[str, list[float]]] = {
        name: {change: [] for change in changes} for name in REPOSITORY_NAMES
    }
    selected_prefix = read_file_counts()["selectedFilePrefix"]
    for round_number in range(COMMIT_ROUNDS):
        for name in REPOSITORY_NAMES if round_number % 2 == 0 else reversed(REPOSITORY_NAMES):
            replace_source_files_and_commit(name, f"{selected_input}-{round_number}-{name}")
            seconds[name]["all files"].append(time_idle_repository_evaluation(name))
            check_all_job_derivations_exist(name)
            client.succeed(f"echo changed > {REPOSITORIES_DIRECTORY}/{name}/files/1/{selected_prefix}aaa")
            commit_new_input(name, [])
            seconds[name]["one file"].append(time_idle_repository_evaluation(name))
            check_all_job_derivations_exist(name)
            known_derivations = count_known_derivations()
            commit_new_input(name, ["commit_only_value"])
            for change in ("no file", "same commit"):
                seconds[name][change].append(time_idle_repository_evaluation(name))
                check_all_job_derivations_reported(name)
            check_no_new_derivations(known_derivations)

    print(f"Seconds: {seconds}")
    counts = read_file_counts()
    selected_files = counts["folderCount"] * (counts["filesPerFolder"] // 2)
    filtered, reference = seconds["filtered-sources"], seconds["no-sources"]
    first_seconds = statistics.median(filtered["all files"]) - statistics.median(reference["all files"])
    save_metric_value("first_eval_us_per_file_empty_store", first_seconds * 1e6 / selected_files)
    save_metric_value("changed_source_file_eval_seconds", statistics.median(filtered["one file"]))
    save_metric_value("no_source_change_eval_seconds", statistics.median(filtered["no file"]))
    without_sources = [*reference["one file"], *reference["no file"]]
    save_metric_value("eval_without_source_files_seconds", statistics.median(without_sources))
    save_metric_value("same_commit_eval_seconds", statistics.median(filtered["same commit"]))


def check(selected_input: str) -> None:
    pass
