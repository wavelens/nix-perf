# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

COMPARISON_ROUNDS = 5


def get_job_address(repository_name: str) -> str:
    return f"{REPOSITORIES_DIRECTORY}/{repository_name}#hydraJobs.job"


def evaluate_flake_as_user(command: str, timeout_seconds: float) -> None:
    results_file = "/tmp/evaluation-results"
    run_client_command_with_timeout(
        f"runuser --login evaluator --command {shlex.quote(command)} > {results_file}", timeout_seconds
    )
    lines = client.succeed(f"grep '\"error\":' {results_file} || true").splitlines()
    results = [json.loads(line) for line in lines if line.startswith("{")]
    if errors := [str(result["error"]) for result in results if result.get("error")]:
        raise ToolFailure("\n".join(errors))


def check_derivation_matches_nix(repository_name: str) -> None:
    expected = client.succeed(f"nix eval --raw --read-only {get_job_address(repository_name)}.drvPath")
    status, _ = client.execute(f"nix-store --check-validity {expected}")
    if status != 0:
        raise ToolFailure(f"The tool didn't write the same .drv file as Nix: {expected}")


def check_all_job_derivations_exist(repository_name: str) -> None:
    list_derivations = "builtins.concatMap (job: [ job.drvPath ]) (builtins.attrValues jobs)"
    flake = f"{REPOSITORIES_DIRECTORY}/{repository_name}#hydraJobs"
    separate_lines = f"jobs: builtins.concatStringsSep \"\\n\" ({list_derivations})"
    client.succeed(
        f"nix eval --raw --read-only {flake} --apply {shlex.quote(separate_lines)} > /tmp/expected-derivations",
    )
    missing = client.succeed("xargs nix-store --check-validity --print-invalid < /tmp/expected-derivations").split()
    assert not missing, f"The tool didn't write {len(missing)} .drv files that Nix expects, for example {missing[0]}."


def compare_repository_evaluation_times(
    small_repository: str, large_repository: str, evaluate: Callable[[str], None], check_result: Callable[[str], None]
) -> tuple[float, float]:
    names = [small_repository, large_repository]
    elapsed_ms: dict[str, list[float]] = {name: [] for name in names}
    cpu_ms: dict[str, list[float]] = {name: [] for name in names}
    for round_number in range(COMPARISON_ROUNDS):
        for name in names if round_number % 2 == 0 else reversed(names):
            commit_new_input(name, ["input"])
            sync_and_wait_for_vms_idle(machines_qemu)
            cpu_start = read_vm_cpu_time_ms(client)
            start = time.monotonic()
            evaluate(name)
            elapsed_ms[name].append((time.monotonic() - start) * 1000)
            cpu_ms[name].append(read_vm_cpu_time_ms(client) - cpu_start)
            check_result(name)

    print(f"Elapsed milliseconds: {elapsed_ms}. CPU milliseconds: {cpu_ms}.")
    elapsed_medians, cpu_medians = (
        [statistics.median(values[name]) for name in names] for values in (elapsed_ms, cpu_ms)
    )
    return elapsed_medians[1] - elapsed_medians[0], cpu_medians[1] - cpu_medians[0]
