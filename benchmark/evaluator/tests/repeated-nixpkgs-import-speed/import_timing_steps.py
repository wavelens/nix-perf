# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

EVALUATION_TIMEOUT_SECONDS = 1800


def prepare(selected_input: str) -> None:
    lock_flake_repositories()
    wait_until_service_ready()
    for name in REPOSITORY_NAMES:
        evaluate_all_flake_jobs(name, EVALUATION_TIMEOUT_SECONDS)


def measure(selected_input: str) -> None:
    import_counts = json.loads(
        client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/nixpkgs_import_counts.json")
    )
    additional_imports = import_counts["many-imports"] - import_counts["few-imports"]
    elapsed_ms, cpu_ms = compare_repository_evaluation_times(
        "few-imports",
        "many-imports",
        lambda name: evaluate_all_flake_jobs(name, EVALUATION_TIMEOUT_SECONDS),
        check_all_job_derivations_exist,
    )
    save_metric_value("additional_elapsed_ms_per_import", elapsed_ms / additional_imports)
    save_metric_value("additional_cpu_ms_per_import", cpu_ms / additional_imports)


def check(selected_input: str) -> None:
    pass
