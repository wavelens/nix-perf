# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EVALUATION_TIMEOUT_SECONDS = 1800
ROUND_COUNT = 3
METRIC_NAMES_BY_REPOSITORY = {
    "all-configs-one-job": ("large_job_eval_seconds_8_cores", "large_job_speedup_8_vs_1"),
    "one-job-per-config": ("independent_jobs_eval_seconds_8_cores", "independent_jobs_speedup_8_vs_1"),
}


@contextmanager
def limit_cpu_cores(core_count: int) -> Generator[None]:
    all_cores = int(client.succeed("nproc"))
    turned_off = range(core_count, all_cores)
    for state in (0, 1):
        for core in turned_off:
            client.succeed(f"echo {state} > /sys/devices/system/cpu/cpu{core}/online")
        if state == 0:
            assert int(client.succeed("nproc")) == core_count
            yield
    assert int(client.succeed("nproc")) == all_cores


def evaluate_repository_jobs(name: str) -> None:
    evaluate = evaluate_flake if name == "all-configs-one-job" else evaluate_all_flake_jobs
    evaluate(name, EVALUATION_TIMEOUT_SECONDS)


def prepare(selected_input: str) -> None:
    wait_until_service_ready()
    for name in REPOSITORY_NAMES:
        evaluate_repository_jobs(name)


def measure(selected_input: str) -> None:
    most_cores = int(client.succeed("nproc"))
    seconds: dict[tuple[str, int], list[float]] = {
        (name, cores): [] for name in REPOSITORY_NAMES for cores in (1, most_cores)
    }
    for round_number in range(ROUND_COUNT):
        for name, cores in list(seconds) if round_number % 2 == 0 else reversed(list(seconds)):
            commit_new_input(name, ["input"])
            with limit_cpu_cores(cores):
                seconds[name, cores].append(
                    measure_evaluation_seconds_on_idle_machine(lambda name=name: evaluate_repository_jobs(name))
                )
            check_all_job_derivations_exist(name)
            check_all_job_derivations_reported(name)

    print(f"Seconds by repository and number of CPU cores: {seconds}")
    for name, (seconds_metric, speedup_metric) in METRIC_NAMES_BY_REPOSITORY.items():
        parallel_seconds = statistics.median(seconds[name, most_cores])
        save_metric_value(seconds_metric, parallel_seconds)
        save_metric_value(speedup_metric, statistics.median(seconds[name, 1]) / parallel_seconds)


def check(selected_input: str) -> None:
    pass
