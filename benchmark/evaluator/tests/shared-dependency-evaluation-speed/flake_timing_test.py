# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EVALUATION_TIMEOUT_SECONDS = 1800
COMMIT_ROUNDS = 3
CHANGED_KEYS_BY_METRIC_SUFFIX = {
    "": ["input", "shared_input"],
    "_new_jobs_known_dependencies": ["input"],
    "_no_package_change": ["commit_only_value"],
}
SAME_COMMIT = "same_commit"


def prepare(selected_input: str) -> None:
    wait_until_service_ready()
    for name in REPOSITORY_NAMES:
        write_job_attribute_file(name)
        evaluate_all_flake_jobs_cached(name, EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    times: dict[str, dict[str, list[tuple[float, float]]]] = {
        name: {state: [] for state in [*CHANGED_KEYS_BY_METRIC_SUFFIX, SAME_COMMIT]} for name in REPOSITORY_NAMES
    }

    def measure_state(name: str, state: str) -> None:
        times[name][state].append(
            measure_evaluation_times_on_idle_machine(
                lambda: evaluate_all_flake_jobs_cached(name, EVALUATION_TIMEOUT_SECONDS)
            )
        )

    for round_number in range(COMMIT_ROUNDS):
        for name in REPOSITORY_NAMES if round_number % 2 == 0 else reversed(REPOSITORY_NAMES):
            for state, changed_keys in CHANGED_KEYS_BY_METRIC_SUFFIX.items():
                known_derivations = count_known_derivations()
                commit_new_input(name, changed_keys)
                measure_state(name, state)
                if "input" in changed_keys:
                    check_all_job_derivations_exist(name)
                check_all_job_derivations_reported(name)
            measure_state(name, SAME_COMMIT)
            check_all_job_derivations_reported(name)
            check_no_new_derivations(known_derivations)

    print(f"Elapsed and CPU milliseconds: {times}")
    size = json.loads(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/graph_size.json"))
    derivations = 2 * size["jobCount"]
    for name in REPOSITORY_NAMES:
        metric = name.replace("-", "_")
        for suffix in CHANGED_KEYS_BY_METRIC_SUFFIX:
            elapsed_ms = statistics.median(elapsed for elapsed, _ in times[name][suffix])
            save_metric_value(f"ms_per_derivation_{metric}{suffix}", elapsed_ms / derivations)
        cpu_ms = statistics.median(cpu for _, cpu in times[name][""])
        save_metric_value(f"cpu_ms_per_derivation_{metric}", cpu_ms / derivations)
    same_commit_ms = statistics.median(elapsed for elapsed, _ in times["shared-dependencies"][SAME_COMMIT])
    save_metric_value("same_commit_eval_seconds", same_commit_ms / 1000)


def check(selected_input: str) -> None:
    pass
