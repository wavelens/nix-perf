# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EVALUATION_TIMEOUT_SECONDS = 1800
COMMITS_PER_ROUND = 3


def commit_round_flake_files(repository_name: str, round_number: int, folder: str = "") -> None:
    repository = f"{REPOSITORIES_DIRECTORY}/{repository_name}"
    client.succeed(
        f"cp {repository}/rounds/{round_number}/{repository_name}/{folder}/flake.* {repository}",
        f"git -C {repository} add --all",
    )
    commit_new_input(repository_name, ["input"])


def count_archive_downloads() -> int:
    return int(flake_input_archive_server.succeed("grep --count '\"GET .* 200 ' /var/log/nginx/access.log || true"))


def time_idle_repository_evaluation(repository_name: str) -> float:
    return measure_evaluation_seconds_on_idle_machine(
        lambda: evaluate_flake(repository_name, EVALUATION_TIMEOUT_SECONDS)
    )


def count_flake_lock_inputs(repository_name: str) -> int:
    lock_file = client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{repository_name}/flake.lock")
    return len(json.loads(lock_file)["nodes"]) - 1
