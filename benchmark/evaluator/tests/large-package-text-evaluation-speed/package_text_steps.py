# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EVALUATION_TIMEOUT_SECONDS = 1800
COMMIT_ROUNDS = 3
CHANGED_KEYS_BY_STATE = {
    "first_eval": ["input", "shared_input"],
    "half_of_graph_known": ["input"],
    "whole_graph_known": ["commit_only_value"],
    "same_commit": [],
}
NEW_PACKAGE_SHARE_BY_STATE = {"first_eval": 1.0, "half_of_graph_known": 0.5, "whole_graph_known": 0, "same_commit": 0}


def measure_evaluation_seconds(repository_name: str, state: str, package_count: int) -> float:
    if changed_keys := CHANGED_KEYS_BY_STATE[state]:
        commit_new_input(repository_name, changed_keys)
    known_derivations = count_known_derivations()
    seconds = measure_evaluation_seconds_on_idle_machine(
        lambda: evaluate_all_flake_jobs_cached(repository_name, EVALUATION_TIMEOUT_SECONDS)
    )
    check_all_job_derivations_exist(repository_name)
    check_all_job_derivations_reported(repository_name)
    new_derivations = count_known_derivations() - known_derivations
    expected = package_count * NEW_PACKAGE_SHARE_BY_STATE[state]
    assert new_derivations == expected, f"The tool wrote {new_derivations} .drv files instead of {expected}."
    return seconds


def prepare(selected_input: str) -> None:
    wait_until_service_ready()
    for name in REPOSITORY_NAMES:
        write_job_attribute_file(name)
        evaluate_all_flake_jobs_cached(name, EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    package_count = int(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/large-text/package_count.json"))
    seconds: dict[str, list[float]] = {f"large_text_{state}_seconds": [] for state in CHANGED_KEYS_BY_STATE}
    seconds["small_text_first_eval_seconds"] = []
    evaluations = [("large-text", list(CHANGED_KEYS_BY_STATE)), ("small-text", ["first_eval"])]
    for round_number in range(COMMIT_ROUNDS):
        for name, states in evaluations if round_number % 2 == 0 else reversed(evaluations):
            for state in states:
                metric = f"{name.replace('-', '_')}_{state}_seconds"
                seconds[metric].append(measure_evaluation_seconds(name, state, package_count))
    print(f"Seconds: {seconds}")
    for metric, values in seconds.items():
        save_metric_value(metric, statistics.median(values))


def check(selected_input: str) -> None:
    pass
