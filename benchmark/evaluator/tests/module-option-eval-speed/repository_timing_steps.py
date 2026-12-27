# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EVALUATION_TIMEOUT_SECONDS = 1800


def prepare(selected_input: str) -> None:
    wait_until_service_ready()
    for name in REPOSITORY_NAMES:
        evaluate_flake(name, EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    counts = json.loads(
        client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/module_option_group_counts.json")
    )
    options = {
        name: counts["moduleCount"] * counts["optionsPerGroup"] * groups
        for name, groups in counts["optionGroupCountsByRepo"].items()
    }
    elapsed_ms, cpu_ms = compare_repository_evaluation_times(
        "few-options",
        "many-options",
        lambda name: evaluate_flake(name, EVALUATION_TIMEOUT_SECONDS),
        check_derivation_matches_nix,
    )
    additional_options = options["many-options"] - options["few-options"]
    save_metric_value("elapsed_us_per_option", elapsed_ms * 1000 / additional_options)
    save_metric_value("cpu_us_per_option_all_cores", cpu_ms * 1000 / additional_options)


def check(selected_input: str) -> None:
    pass
