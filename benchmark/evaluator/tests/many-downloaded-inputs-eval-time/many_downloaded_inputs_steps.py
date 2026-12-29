# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

def prepare(selected_input: str) -> None:
    flake_input_archive_server.wait_for_open_port(80)
    wait_until_service_ready()
    commit_round_flake_files("twenty-input-benchmark", 0)
    evaluate_flake("twenty-input-benchmark", EVALUATION_TIMEOUT_SECONDS)


def time_known_and_new_inputs(metric_name_end: str, new_input_rounds: range) -> None:
    name = "twenty-input-benchmark"
    for metric_name_start, rounds in (
        ("known_inputs_eval", [0] * COMMITS_PER_ROUND),
        ("new_inputs_eval", new_input_rounds),
    ):
        seconds = []
        downloads = []
        for round_number in rounds:
            commit_round_flake_files(name, round_number)
            earlier_downloads = count_archive_downloads()
            seconds.append(time_idle_repository_evaluation(name))
            downloads.append(count_archive_downloads() - earlier_downloads)
            assert round_number == 0 or downloads[-1] >= count_flake_lock_inputs(name), (
                "The machine already had some inputs."
            )
            check_all_job_derivations_exist(name, "--store /root/nix-comparison-store")
            check_all_job_derivations_reported(name)
        print(f"{metric_name_start}_{metric_name_end}: {seconds}, downloads: {downloads}")
        save_metric_value(f"{metric_name_start}_{metric_name_end}", statistics.median(seconds))


def measure(selected_input: str) -> None:
    round_count = int(client.succeed(f"ls {REPOSITORIES_DIRECTORY}/cache-fill-benchmark/rounds | wc --lines"))
    middle_round = (round_count + 1) // 2
    time_known_and_new_inputs("before_other_downloads_seconds", range(1, middle_round))
    for round_number in range(round_count):
        commit_round_flake_files("cache-fill-benchmark", round_number)
        evaluate_flake("cache-fill-benchmark", EVALUATION_TIMEOUT_SECONDS)
    time_known_and_new_inputs("after_other_downloads_seconds", range(middle_round, round_count))


def check(selected_input: str) -> None:
    pass
