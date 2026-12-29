# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

def run_evaluation_commands(commands: list[str], at_once: bool, timeout_seconds: float) -> None:
    result_files = [f"/tmp/evaluation-results-{number}" for number in range(len(commands))]
    background = " & processes+=($!)" if at_once else " || exit"
    script = [f"({command}) > {file}{background}" for command, file in zip(commands, result_files, strict=True)]
    if at_once:
        script.append('for process in "${processes[@]}"; do wait "$process" || exit; done')
    evaluate_flake_as_user("\n".join([*script, f"cat {' '.join(result_files)}"]), timeout_seconds)


def evaluate_flake(repository_name: str, timeout_seconds: float) -> None:
    evaluate_flake_as_user(flake_evaluation_command(repository_name), timeout_seconds)


def evaluate_flakes(repository_names: list[str], at_once: bool, timeout_seconds: float) -> None:
    run_evaluation_commands([flake_evaluation_command(name) for name in repository_names], at_once, timeout_seconds)
