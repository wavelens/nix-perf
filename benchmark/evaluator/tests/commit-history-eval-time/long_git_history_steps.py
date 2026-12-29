# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

COMMIT_ROUNDS = 5
EVALUATION_TIMEOUT_SECONDS = 1800
WRITE_COMMITS_SCRIPT = """{
  print "commit refs/heads/main"
  print "committer client <client@localhost> " 1000000000 + 60 * $1 " +0000"
  print "data 7\\nchanged"
  if ($1 == 1) print "from refs/heads/main^0"
  print "M 100644 inline commit-number"
  print "data " length($1) "\\n" $1
}"""


def add_git_commits_in_vm(repository_name: str, commit_count: int) -> None:
    repository = f"{REPOSITORIES_DIRECTORY}/{repository_name}"
    client.succeed(
        f"seq {commit_count} | awk {shlex.quote(WRITE_COMMITS_SCRIPT)} | git -C {repository} fast-import --quiet",
        f"git -C {repository} reset --quiet --hard",
        f"git -C {repository} commit-graph write --reachable",
        f"chown -R git:git {repository}",
    )


def evaluate_and_check_nix(repository_name: str) -> float:
    seconds = measure_evaluation_seconds_on_idle_machine(
        lambda: evaluate_flake(repository_name, EVALUATION_TIMEOUT_SECONDS)
    )
    check_derivation_matches_nix(repository_name)
    return seconds


def prepare(selected_input: str) -> None:
    wait_until_service_ready()
    commit_counts = json.loads(client.succeed("cat /etc/commit-counts.json"))
    for name in REPOSITORY_NAMES:
        add_git_commits_in_vm(name, commit_counts[name])
    evaluate_flake("short-history", EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    save_metric_value("long_history_first_evaluation_seconds", evaluate_and_check_nix("long-history"))
    new_commit_seconds: dict[str, list[float]] = {name: [] for name in REPOSITORY_NAMES}
    same_commit_seconds: dict[str, list[float]] = {name: [] for name in REPOSITORY_NAMES}
    for round_number in range(COMMIT_ROUNDS):
        for name in REPOSITORY_NAMES if round_number % 2 == 0 else reversed(REPOSITORY_NAMES):
            commit_new_input(name, ["input"])
            new_commit_seconds[name].append(evaluate_and_check_nix(name))
            same_commit_seconds[name].append(evaluate_and_check_nix(name))

    print(f"Seconds for new commits: {new_commit_seconds}. Seconds for the same commits: {same_commit_seconds}.")
    for name in REPOSITORY_NAMES:
        prefix = name.replace("-", "_")
        save_metric_value(f"{prefix}_new_commit_seconds", statistics.median(new_commit_seconds[name]))
        save_metric_value(f"{prefix}_same_commit_seconds", statistics.median(same_commit_seconds[name]))


def check(selected_input: str) -> None:
    pass
