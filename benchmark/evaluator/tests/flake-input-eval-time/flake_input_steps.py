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


def prepare(selected_input: str) -> None:
    flake_input_archive_server.wait_for_open_port(80)
    wait_until_service_ready()
    for name in REPOSITORY_NAMES:
        commit_round_flake_files(name, 0)
        evaluate_flake(name, EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    changes = ("new inputs", "half new inputs", "new packages", "no change", "same commit")
    seconds: dict[str, dict[str, list[float]]] = {
        name: {change: [] for change in changes} for name in REPOSITORY_NAMES
    }
    round_count = int(client.succeed(f"ls {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/rounds | wc --lines"))
    input_count = int(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/flake_lock_input_count.json"))
    for round_number in range(1, round_count):
        for name in REPOSITORY_NAMES if round_number % 2 == 0 else reversed(REPOSITORY_NAMES):
            commit_round_flake_files(name, round_number)
            downloads = count_archive_downloads()
            seconds[name]["new inputs"].append(time_idle_repository_evaluation(name))
            first_downloads = count_archive_downloads() - downloads
            commit_round_flake_files(name, round_number, "half_updated_inputs")
            seconds[name]["half new inputs"].append(time_idle_repository_evaluation(name))
            half_downloads = count_archive_downloads() - downloads - first_downloads
            for _ in range(COMMITS_PER_ROUND):
                commit_new_input(name, ["input"])
                seconds[name]["new packages"].append(time_idle_repository_evaluation(name))
                known_derivations = count_known_derivations()
                commit_new_input(name, ["commit_only_value"])
                for change in ("no change", "same commit"):
                    seconds[name][change].append(time_idle_repository_evaluation(name))
                check_no_new_derivations(known_derivations)
            later_downloads = count_archive_downloads() - downloads - first_downloads - half_downloads
            print(
                f"{name} downloads: {first_downloads} in the first evaluation,"
                f" {half_downloads} after the update of half of the inputs, {later_downloads} later"
            )
            assert name != "used-inputs" or (
                first_downloads >= input_count and half_downloads >= input_count // 2
            ), "The machine already had some inputs."
            # Nix downloads the used inputs for this check. A separate store keeps them away from the measured tool.
            check_all_job_derivations_exist(name, "--store /root/nix-comparison-store")
            check_all_job_derivations_reported(name)

    print(f"Seconds: {seconds}")
    medians = {
        name: {change: statistics.median(values) for change, values in by_change.items()}
        for name, by_change in seconds.items()
    }
    download_seconds = medians["used-inputs"]["new inputs"] - medians["no-inputs"]["new inputs"]
    save_metric_value("first_eval_ms_per_input", download_seconds * 1000 / input_count)
    for metric, name, change in (
        ("unused_inputs_first_eval_seconds", "unused-inputs", "new inputs"),
        ("first_eval_no_inputs_seconds", "no-inputs", "new inputs"),
        ("half_inputs_change_eval_seconds", "used-inputs", "half new inputs"),
        ("all_inputs_package_change_same_lock_eval_seconds", "used-inputs", "new packages"),
        ("all_inputs_no_package_or_lock_change_eval_seconds", "used-inputs", "no change"),
        ("unused_inputs_package_change_eval_seconds", "unused-inputs", "new packages"),
        ("commit_eval_seconds_no_inputs", "no-inputs", "new packages"),
        ("same_commit_eval_seconds", "used-inputs", "same commit"),
    ):
        save_metric_value(metric, medians[name][change])


def check(selected_input: str) -> None:
    pass
