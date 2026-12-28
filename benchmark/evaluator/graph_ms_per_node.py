# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EVALUATION_TIMEOUT_SECONDS = 1800
GRAPH_STATE_ROUNDS = 3


def count_graph_nodes() -> int:
    size = json.loads(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/flake1/graph_size.json"))
    nodes: int = size["breadth"] * size["depth"]
    return nodes


def measure_flake1_seconds() -> float:
    return measure_evaluation_seconds_on_idle_machine(lambda: evaluate_flake("flake1", EVALUATION_TIMEOUT_SECONDS))


def prepare(selected_input: str) -> None:
    wait_until_service_ready()
    evaluate_flake("flake1", EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {
        "first_eval_ms_per_derivation": [],
        "ms_per_derivation_lower_half_known": [],
        "eval_seconds_whole_graph_known": [],
        "same_commit_eval_seconds": [],
    }
    for _ in range(GRAPH_STATE_ROUNDS):
        commit_new_input("flake1", ["input", "shared_input"])
        seconds["first_eval_ms_per_derivation"].append(measure_flake1_seconds())
        check_all_job_derivations_exist("flake1")
        commit_new_input("flake1", ["input"])
        seconds["ms_per_derivation_lower_half_known"].append(measure_flake1_seconds())
        check_all_job_derivations_exist("flake1")
        known_derivations = count_known_derivations()
        commit_new_input("flake1", ["commit_only_value"])
        for metric in ["eval_seconds_whole_graph_known", "same_commit_eval_seconds"]:
            seconds[metric].append(measure_flake1_seconds())
            check_all_job_derivations_reported("flake1")
        check_no_new_derivations(known_derivations)

    print(f"Seconds: {seconds}")
    nodes = count_graph_nodes()
    for metric, values in seconds.items():
        factor = 1 if "seconds" in metric else 1000 / nodes
        save_metric_value(metric, statistics.median(values) * factor)


def check(selected_input: str) -> None:
    pass
