# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EVALUATION_TIMEOUT_SECONDS = 1800
COMMIT_ROUNDS = 3
CHANGED_FILE_NAMES = {"all_changed": "*.nix", "one_changed": "0.nix"}


def set_nix_version_and_commit(repository_name: str, file_name_pattern: str, version: str) -> None:
    repository = f"{REPOSITORIES_DIRECTORY}/{repository_name}"
    edit = f's/^  fileVersion = .*/  fileVersion = "{version}";/'
    client.succeed(
        f"find {repository}/large-files {repository}/small-files -name '{file_name_pattern}' -print0"
        f" | xargs --null sed --in-place {shlex.quote(edit)}"
    )
    commit_new_input(repository_name, ["input"])
    client.succeed(f"git -C {repository} gc --quiet", f"chown -R git:git {repository}")


def prepare(selected_input: str) -> None:
    wait_until_service_ready()
    for name in REPOSITORY_NAMES:
        evaluate_flake(name, EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    seconds: dict[str, list[float]] = {
        f"{name.replace('-', '_')}_import_{change}_seconds": []
        for name in REPOSITORY_NAMES
        for change in CHANGED_FILE_NAMES
    }
    for round_number in range(COMMIT_ROUNDS):
        for name in REPOSITORY_NAMES if round_number % 2 == 0 else reversed(REPOSITORY_NAMES):
            for change, file_name_pattern in CHANGED_FILE_NAMES.items():
                version = f"{selected_input}-{name}-{round_number}-{change}"
                set_nix_version_and_commit(name, file_name_pattern, version)
                seconds[f"{name.replace('-', '_')}_import_{change}_seconds"].append(
                    measure_evaluation_seconds_on_idle_machine(
                        lambda name=name: evaluate_flake(name, EVALUATION_TIMEOUT_SECONDS)
                    )
                )
                check_derivation_matches_nix(name)

    print(f"Seconds: {seconds}")
    for metric, values in seconds.items():
        save_metric_value(metric, statistics.median(values))


def check(selected_input: str) -> None:
    pass
