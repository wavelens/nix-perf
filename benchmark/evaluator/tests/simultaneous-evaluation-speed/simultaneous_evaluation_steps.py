# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EVALUATION_TIMEOUT_SECONDS = 1800
ROUND_COUNT = 3
CHANGED_KEYS_BY_STATE = {
    "first_eval": ["input", "shared_input"],
    "half_of_graph_known": ["input"],
    "whole_graph_known": ["commit_only_value"],
    "same_commit": [],
}


def give_each_flake_its_own_graph() -> None:
    for name in REPOSITORY_NAMES:
        file = f"{REPOSITORIES_DIRECTORY}/{name}/benchmark.json"
        selected = json.loads(client.succeed(f"cat {file}"))
        selected["shared_input"] = selected["input"]
        client.succeed(f"echo {shlex.quote(json.dumps(selected))} > {file}")
        commit_new_input(name, ["input"])


def measure_all_flakes_seconds(changed_keys: list[str], at_once: bool) -> float:
    if changed_keys:
        for name in REPOSITORY_NAMES:
            commit_new_input(name, changed_keys)
    known_derivations = count_known_derivations()
    seconds = measure_evaluation_seconds_on_idle_machine(
        lambda: evaluate_flakes(REPOSITORY_NAMES, at_once, EVALUATION_TIMEOUT_SECONDS)
    )
    if "input" not in changed_keys:
        check_no_new_derivations(known_derivations)
    for name in REPOSITORY_NAMES:
        check_all_job_derivations_exist(name)
        check_all_job_derivations_reported(name)
    return seconds


def prepare(selected_input: str) -> None:
    wait_until_service_ready()
    give_each_flake_its_own_graph()
    evaluate_flakes(REPOSITORY_NAMES, True, EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    seconds: dict[tuple[str, bool], list[float]] = {
        (state, at_once): [] for state in CHANGED_KEYS_BY_STATE for at_once in (True, False)
    }
    for round_number in range(ROUND_COUNT):
        for at_once in (True, False) if round_number % 2 == 0 else (False, True):
            for state, changed_keys in CHANGED_KEYS_BY_STATE.items():
                seconds[state, at_once].append(measure_all_flakes_seconds(changed_keys, at_once))

    print(f"Seconds by state and simultaneous start: {seconds}")
    for state in CHANGED_KEYS_BY_STATE:
        at_once_seconds = statistics.median(seconds[state, True])
        save_metric_value(f"{state}_seconds_at_once", at_once_seconds)
        save_metric_value(f"{state}_speedup_at_once", statistics.median(seconds[state, False]) / at_once_seconds)


def check(selected_input: str) -> None:
    pass
