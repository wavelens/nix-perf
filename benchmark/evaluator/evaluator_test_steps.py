# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

COMPARISON_ROUNDS = 5
EVALUATION_RESULTS_FILE = "/tmp/evaluation-results"
EXTRACT_DRV_PATHS_COMMAND = (
    f"grep --only-matching --extended-regexp '/nix/store/[^\"\\]+\\.drv' {EVALUATION_RESULTS_FILE}"
)


def get_flake_address(repository_name: str) -> str:
    repository = f"{REPOSITORIES_DIRECTORY}/{repository_name}"
    return f"git+file://{repository}?rev=$(git -C {repository} rev-parse HEAD)"


def get_job_address(repository_name: str) -> str:
    return f'"{get_flake_address(repository_name)}#hydraJobs.job"'


def job_attributes_file_path(repository_name: str) -> str:
    return f"/tmp/job-attributes-{repository_name}"


def write_job_attribute_file(repository_name: str) -> None:
    flake = f'"{get_flake_address(repository_name)}#hydraJobs"'
    write_attribute = "name: ''#hydraJobs.\"${name}\"''"
    list_attributes = f'jobs: builtins.concatStringsSep "\\n" (map ({write_attribute}) (builtins.attrNames jobs))'
    client.succeed(
        f"nix eval --raw {flake} --apply {shlex.quote(list_attributes)} > {job_attributes_file_path(repository_name)}",
        timeout=600,
    )


def lock_flake_repositories() -> None:
    for name in REPOSITORY_NAMES:
        repository = f"{REPOSITORIES_DIRECTORY}/{name}"
        client.wait_until_succeeds(f"nix flake lock {repository}", timeout=600)
        client.succeed(f"git -C {repository} add --all")
        commit_new_input(name, ["input"])


def evaluate_flake_as_user(command: str, timeout_seconds: float) -> None:
    run_client_command_with_timeout(
        f"runuser --login evaluator --command {shlex.quote(command)} > {EVALUATION_RESULTS_FILE}", timeout_seconds
    )
    lines = client.succeed(f"grep '\"error\":' {EVALUATION_RESULTS_FILE} || true").splitlines()
    results = [json.loads(line) for line in lines if line.startswith("{")]
    if errors := [str(result["error"]) for result in results if result.get("error")]:
        raise ToolFailure("\n".join(errors))


def check_derivation_matches_nix(repository_name: str) -> None:
    expected = client.succeed(f"nix eval --raw --read-only {get_job_address(repository_name)}.drvPath")
    status, _ = client.execute(f"nix-store --check-validity {expected}")
    if status != 0:
        raise ToolFailure(f"The tool didn't write the same .drv file as Nix: {expected}")


def check_all_job_derivations_exist(repository_name: str, comparison_store_option: str = "") -> None:
    list_derivations = "builtins.concatMap (job: [ job.drvPath ]) (builtins.attrValues jobs)"
    flake = f'"{get_flake_address(repository_name)}#hydraJobs"'
    separate_lines = f"jobs: builtins.concatStringsSep \"\\n\" ({list_derivations})"
    client.succeed(
        f"nix eval --raw --read-only {comparison_store_option} {flake} --apply {shlex.quote(separate_lines)}"
        " > /tmp/expected-derivations",
    )
    missing = client.succeed("xargs nix-store --check-validity --print-invalid < /tmp/expected-derivations").split()
    assert not missing, f"The tool didn't write {len(missing)} .drv files that Nix expects, for example {missing[0]}."


def check_all_job_derivations_reported(repository_name: str) -> None:
    list_reported = last_reported_drv_store_paths_command(repository_name)
    if list_reported is None:
        return
    unreported = client.succeed(
        f"({list_reported} || true) | sort --unique > /tmp/reported-derivations",
        "sort --unique /tmp/expected-derivations | comm -23 - /tmp/reported-derivations > /tmp/unreported-derivations",
        "sed --quiet '1p;$=' /tmp/unreported-derivations",
    ).split()
    assert not unreported, f"The tool didn't report {unreported[-1]} .drv files, for example {unreported[0]}."


def count_known_derivations() -> int:
    query = "SELECT count(*) FROM ValidPaths WHERE path GLOB '*.drv'"
    wait_for_lock = "-cmd '.timeout 60000'"
    return int(client.succeed(f"sqlite3 -readonly {wait_for_lock} /nix/var/nix/db/db.sqlite {shlex.quote(query)}"))


def check_no_new_derivations(known_derivations: int) -> None:
    new_derivations = count_known_derivations() - known_derivations
    assert new_derivations == 0, f"The tool wrote {new_derivations} .drv files although no package changed."


def measure_evaluation_times_on_idle_machine(evaluate: Callable[[], None]) -> tuple[float, float]:
    sync_and_wait_for_vms_idle(machines_qemu)
    cpu_start = read_vm_cpu_time_ms(client)
    start = time.monotonic()
    evaluate()
    elapsed_ms = (time.monotonic() - start) * 1000
    return elapsed_ms, read_vm_cpu_time_ms(client) - cpu_start


def measure_evaluation_seconds_on_idle_machine(evaluate: Callable[[], None]) -> float:
    elapsed_ms, _ = measure_evaluation_times_on_idle_machine(evaluate)
    return elapsed_ms / 1000


def write_random_files_to_repo(
    repository_name: str,
    password: str,
    folder_count: int,
    files_per_folder: int,
    bytes_per_file: int,
    name_prefix: str,
) -> None:
    repository = f"{REPOSITORIES_DIRECTORY}/{repository_name}"
    client.succeed(
        f"for folder in $(seq {folder_count}); do"
        f" mkdir --parents {repository}/files/$folder"
        f" && head --bytes={files_per_folder * bytes_per_file * 3 // 4} /dev/zero"
        f" | openssl enc -aes-256-ctr -nosalt -pbkdf2 -pass pass:{password}-{name_prefix}$folder"
        f" | base64 --wrap=0 | split --bytes={bytes_per_file} --suffix-length=3"
        f" - {repository}/files/$folder/{name_prefix} || exit 1; done",
        f"git -C {repository} add --all",
    )


def compare_repository_evaluation_times(
    small_repository: str, large_repository: str, evaluate: Callable[[str], None], check_result: Callable[[str], None]
) -> tuple[float, float]:
    repository_names = [small_repository, large_repository]
    elapsed_ms: dict[str, list[float]] = {name: [] for name in repository_names}
    cpu_ms: dict[str, list[float]] = {name: [] for name in repository_names}
    for round_number in range(COMPARISON_ROUNDS):
        for name in repository_names if round_number % 2 == 0 else reversed(repository_names):
            commit_new_input(name, ["input"])
            elapsed, cpu = measure_evaluation_times_on_idle_machine(lambda name=name: evaluate(name))
            elapsed_ms[name].append(elapsed)
            cpu_ms[name].append(cpu)
            check_result(name)

    print(f"Elapsed milliseconds: {elapsed_ms}. CPU milliseconds: {cpu_ms}.")
    return (
        statistics.median(elapsed_ms[large_repository]) - statistics.median(elapsed_ms[small_repository]),
        statistics.median(cpu_ms[large_repository]) - statistics.median(cpu_ms[small_repository]),
    )
