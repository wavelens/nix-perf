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


def measure_evaluation_seconds(repository_name: str, state: str) -> float:
    if changed_keys := CHANGED_KEYS_BY_STATE[state]:
        commit_new_input(repository_name, changed_keys)
    known_derivations = count_known_derivations()
    seconds = measure_evaluation_seconds_on_idle_machine(
        lambda: evaluate_all_flake_jobs_cached(repository_name, EVALUATION_TIMEOUT_SECONDS)
    )
    check_all_job_derivations_exist(repository_name)
    check_all_job_derivations_reported(repository_name)
    new_derivations = count_known_derivations() - known_derivations
    expected = NEW_DRV_COUNT_BY_STATE[state]
    assert new_derivations == expected, f"The tool wrote {new_derivations} .drv files instead of {expected}."
    return seconds


def prepare(selected_input: str) -> None:
    wait_until_service_ready()
    for name in REPOSITORY_NAMES:
        write_job_attribute_file(name)
        evaluate_all_flake_jobs_cached(name, EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {}
    evaluations = list(REPOSITORY_TEST_STATES.items())
    for round_number in range(COMMIT_ROUNDS):
        for name, states in evaluations if round_number % 2 == 0 else reversed(evaluations):
            for state in states:
                metric = f"{name.replace('-', '_')}_{state}_seconds"
                seconds.setdefault(metric, []).append(measure_evaluation_seconds(name, state))
    print(f"Seconds: {seconds}")
    for metric, values in seconds.items():
        save_metric_value(metric, statistics.median(values))


def check(selected_input: str) -> None:
    for name, expected in DEPENDENCY_COUNTS_BY_REPO.items():
        check_all_job_derivations_exist(name)
        counts = client.succeed(
            "for package in $(cat /tmp/expected-derivations);"
            " do nix-store --query --references $package | wc --lines; done | sort --unique"
        ).split()
        assert counts == [str(expected)], f"The packages of {name} have {counts} dependencies instead of {expected}."
