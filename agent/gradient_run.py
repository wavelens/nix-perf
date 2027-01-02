# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

"""Run every machine set of a benchmark as an exec job on a Gradient instance.

Each machine set becomes one exec job: a guest with KVM, the closure of the benchmark program and the resources of
the test's virtual machines. The job runs the program that `nix run` runs locally, with the number of its machine set
and the random value of the run, and uploads its results folder as one archive. This computer writes a small flake
that declares the jobs, submits it with the `gradient` command line tool, waits and downloads the archives.
"""

import asyncio
import json
import os
import platform
import shutil
import subprocess
import tarfile
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from agent.benchmark_definition import BenchmarkTest
from agent.result_folders import LoadedRun, RunDescription, combine_run_results, load_run_folder

RESULTS_ARCHIVE = "results.tar.gz"
GUEST_WORK_DIRECTORY = "/work"
JOB_PREFIX = "machine-set-"
RUNNER_NAME = "nix-perf-exec-runner"
SECONDS_BETWEEN_CHECKS = 30
ALLOWED_FAILED_CHECKS = 20
START_RESERVE_MINUTES = 30
EXTRA_CPUS = 2
EXTRA_MEMORY_MB = 4096
EXTRA_DISK_MB = 8192
NIX_SYSTEMS = {"aarch64": "aarch64-linux", "x86_64": "x86_64-linux"}
STATUS_CODES = {"queued": 0, "starting": 1, "running": 2, "completed": 3, "failed": 4, "aborted": 5, "created": 6}
STATUS_NAMES = {0: "queued", 1: "starting", 2: "measuring", 3: "finished", 4: "failed", 5: "aborted", 6: "created"}
FINISHED_STATUSES = {3, 4, 5}
RUNNING_STATUSES = {1, 2}


@dataclass(frozen=True)
class GradientRunChoices:
    server: str
    project: str
    system: str
    flake_url: str
    max_runtime_hours: float
    token_file: Path | None = None
    task: str | None = None
    cache: str | None = None
    cpus: int | None = None
    memory_mb: int | None = None
    disk_mb: int | None = None
    labels: Sequence[str] = ()
    queue_hours: float = 48.0


@dataclass(frozen=True)
class GuestSize:
    cpus: int
    memory_mb: int
    disk_mb: int


@dataclass(frozen=True)
class ExecJob:
    machine_set: int
    id: str
    status: int
    exit_code: int | None
    message: str | None


def own_nix_system() -> str:
    machine = platform.machine()
    if machine not in NIX_SYSTEMS:
        raise ValueError(f"Pass --gradient-system, because the Nix system of {machine} is unknown.")
    return NIX_SYSTEMS[machine]


def gradient_environment(choices: GradientRunChoices) -> dict[str, str]:
    environment = {**os.environ, "GRADIENT_SERVER": choices.server}
    if choices.token_file is not None:
        environment["GRADIENT_TOKEN"] = choices.token_file.read_text().strip()
    return environment


def run_gradient(arguments: Sequence[str], environment: Mapping[str, str], directory: Path | None = None) -> Any:
    """Run the `gradient` command line tool with `--json` and return the `message` of its reply."""
    command = ["gradient", "--json", *arguments]
    reply = subprocess.run(command, capture_output=True, text=True, env=dict(environment), cwd=directory)
    lines = [line for line in reply.stdout.splitlines() if line.startswith("{")]
    envelope: dict[str, Any] = {}
    for line in lines:
        try:
            envelope = json.loads(line)
        except json.JSONDecodeError:
            continue
        if envelope.get("error"):
            raise RuntimeError(f"gradient {' '.join(arguments[:2])} failed: {envelope.get('message')}")
    if reply.returncode and not envelope:
        raise RuntimeError(f"gradient {' '.join(arguments[:2])} failed with exit code {reply.returncode}: {reply.stderr[-2000:].strip()}")
    return envelope.get("message")


def guest_size(benchmark: BenchmarkTest, choices: GradientRunChoices) -> GuestSize:
    machines = benchmark.machines.values()
    cores = sum(machine.cpu_cores * len(machine.vm_names) for machine in machines)
    memory = sum(machine.memory_mib * len(machine.vm_names) for machine in machines)
    disk = sum(machine.disk_mib * len(machine.vm_names) for machine in machines)
    size = GuestSize(
        choices.cpus or cores + EXTRA_CPUS, choices.memory_mb or memory + EXTRA_MEMORY_MB, choices.disk_mb or disk + EXTRA_DISK_MB
    )
    if cores >= size.cpus:
        raise ValueError(
            f"The virtual machines of {benchmark.test} need {cores} CPU cores plus one for the test driver, "
            f"but the exec job gets only {size.cpus} CPUs. Raise --gradient-cpus."
        )
    if memory > size.memory_mb:
        raise ValueError(f"The virtual machines of {benchmark.test} need {memory} MiB, but the exec job gets {size.memory_mb} MB.")
    return size


def job_timeout_seconds(max_runtime_hours: float, expected_minutes: int) -> int:
    needed = (START_RESERVE_MINUTES + expected_minutes) / 60
    if max_runtime_hours < needed:
        raise ValueError(f"Each exec job needs at least {needed:.1f} hours, but --max-runtime is {max_runtime_hours:g}.")
    return int(max_runtime_hours * 3600)


def nix_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("${", "\\${").replace("\n", "\\n") + '"'


def nix_list(items: Sequence[str]) -> str:
    return "[ " + " ".join(nix_string(item) for item in items) + " ]"


def runner_script(program: str, pack_results: str) -> str:
    """The program of every exec job: the benchmark program, then the results folder as one uploaded archive."""
    return f"""#!/bin/sh
# Written by nix-perf for one exec job. The results folder is the last argument of --output.
set -u
results="" previous=""
for argument in "$@"; do
  case "$previous" in --output) results=$argument ;; esac
  previous=$argument
done
export TMPDIR={GUEST_WORK_DIRECTORY}/tmp
mkdir -p "$TMPDIR" "$(dirname "$results")"
{program} "$@"
code=$?
if [ -d "$results" ]; then
  {pack_results} "$results" {GUEST_WORK_DIRECTORY}/{RESULTS_ARCHIVE} && gradient-upload {GUEST_WORK_DIRECTORY}/{RESULTS_ARCHIVE} {RESULTS_ARCHIVE} ||
    echo "nix-perf: the results could not be uploaded" >&2
fi
exit $code
"""


def job_flake(
    description: RunDescription,
    choices: GradientRunChoices,
    size: GuestSize,
    machine_sets: Sequence[int],
    timeout_seconds: int,
) -> str:
    """A flake with one exec app per machine set. Every app runs the same program, so the closure is built once."""
    jobs = []
    for number in machine_sets:
        arguments = [
            "--size", description.size, "--random-value", description.random_value, "--machine-set", str(number),
            "--output", f"{GUEST_WORK_DIRECTORY}/results/{description.name}", *description.repeat_options,
        ]
        jobs.append(f"        {nix_string(f'{JOB_PREFIX}{number}')} = job {nix_list(arguments)};")
    script = nix_string(runner_script("@program@", "@packResults@"))
    script = script.replace("@program@", "${program}").replace("@packResults@", "${packResults}")
    labels = nix_list(list(choices.labels))
    return f"""{{
  description = "nix-perf exec jobs for {description.name}";
  inputs.benchmark.url = {nix_string(choices.flake_url)};
  outputs =
    {{ benchmark, ... }}:
    let
      system = {nix_string(choices.system)};
      program = benchmark.apps.${{system}}.{nix_string(description.app)}.program;
      packResults = "${{benchmark.packages.${{system}}.nix-perf}}/bin/nix-perf pack-results";
      # bash and coreutils of the benchmark's own nixpkgs: both are in the closure of the program already.
      pkgs = benchmark.inputs.nixpkgs.legacyPackages.${{system}};
      runner = derivation {{
        name = {nix_string(RUNNER_NAME)};
        inherit system;
        builder = "${{pkgs.bash}}/bin/bash";
        args = [
          "-c"
          "${{pkgs.coreutils}}/bin/mkdir -p $out/bin && printf '%s' \\"$script\\" > $out/bin/{RUNNER_NAME} && ${{pkgs.coreutils}}/bin/chmod +x $out/bin/{RUNNER_NAME}"
        ];
        script = {script};
      }};
      job = args: {{
        type = "app";
        program = "${{runner}}/bin/{RUNNER_NAME}";
        meta.gradient = {{
          cpus = {size.cpus};
          memoryMb = {size.memory_mb};
          diskMb = {size.disk_mb};
          devices = [ "kvm" ];
          network = true;
          labels = {labels};
          timeout = {timeout_seconds};
          maxSilent = {timeout_seconds};
          retries = 0;
          inherit args;
        }};
      }};
    in
    {{
      packages.${{system}}.runner = runner;
      apps.${{system}} = {{
{chr(10).join(jobs)}
      }};
    }};
}}
"""


def write_job_repository(directory: Path, flake: str) -> None:
    (directory / "flake.nix").write_text(flake)
    git = ["git", "-c", "user.name=nix-perf", "-c", "user.email=nix-perf@localhost", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "--quiet", str(directory)], check=True)
    subprocess.run([*git, "-C", str(directory), "add", "flake.nix"], check=True)
    nix = ["nix", "--extra-experimental-features", "nix-command flakes"]
    subprocess.run([*nix, "flake", "lock", str(directory)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([*git, "-C", str(directory), "add", "flake.nix", "flake.lock"], check=True)
    subprocess.run([*git, "-C", str(directory), "commit", "--quiet", "--message", "nix-perf exec jobs"], check=True)


def upload_closure_to_cache(directory: Path, choices: GradientRunChoices, environment: Mapping[str, str]) -> None:
    """Build the job program here and put its closure into the cache of the project, so the workers build nothing."""
    nix = ["nix", "--extra-experimental-features", "nix-command flakes"]
    reply = subprocess.run(
        [*nix, "build", "--no-link", "--print-out-paths", f"path:{directory}#packages.{choices.system}.runner"],
        check=True,
        capture_output=True,
        text=True,
    )
    path = reply.stdout.strip()
    print(f"Uploading the closure of {path} to the cache {choices.cache}", flush=True)
    run_gradient(["--project", choices.project, "cache", "upload", str(choices.cache), path], environment)


def submit_jobs(directory: Path, choices: GradientRunChoices, environment: Mapping[str, str]) -> str:
    arguments = ["--project", choices.project]
    if choices.task:
        arguments += ["--task", choices.task]
    arguments += ["build", "--background", "--no-link", "--system", choices.system, f"apps.{choices.system}.*"]
    started = run_gradient(arguments, environment, directory)
    return str(started["evaluation"])


def list_jobs(evaluation: str, choices: GradientRunChoices, environment: Mapping[str, str]) -> list[ExecJob]:
    summaries = run_gradient(["--project", choices.project, "exec-job", "list", evaluation], environment) or []
    jobs = []
    for summary in summaries:
        name = str(summary.get("entry_point", ""))
        if not name.rpartition(".")[2].startswith(JOB_PREFIX):
            continue
        number = int(name.rpartition(".")[2].removeprefix(JOB_PREFIX))
        status = summary["status"]
        status = status if isinstance(status, int) else STATUS_CODES[str(status).lower()]
        jobs.append(ExecJob(number, str(summary["id"]), status, summary.get("program_exit_code"), summary.get("message")))
    return sorted(jobs, key=lambda job: job.machine_set)


def evaluation_state(evaluation: str, choices: GradientRunChoices, environment: Mapping[str, str]) -> str:
    """One of running, completed, failed or aborted. Exit codes follow `gradient evaluation wait`."""
    command = ["gradient", "--json", "--project", choices.project, "evaluation", "wait", "--timeout", "1", evaluation]
    reply = subprocess.run(command, capture_output=True, text=True, env=dict(environment))
    return {0: "completed", 1: "failed", 4: "aborted", 5: "running"}.get(reply.returncode, f"unknown ({reply.returncode})")


def abort_quietly(evaluation: str, choices: GradientRunChoices, environment: Mapping[str, str]) -> None:
    try:
        run_gradient(["--project", choices.project, "evaluation", "abort", evaluation], environment)
    except (RuntimeError, OSError) as error:
        print(f"warning: The evaluation {evaluation} could not be aborted: {error}", flush=True)


def job_log_tail(job: ExecJob, choices: GradientRunChoices, environment: Mapping[str, str], lines: int = 40) -> str:
    command = ["gradient", "--project", choices.project, "exec-job", "logs", job.id]
    reply = subprocess.run(command, capture_output=True, text=True, env=dict(environment))
    return "\n".join(reply.stdout.splitlines()[-lines:])


def download_results(
    job: ExecJob, description: RunDescription, choices: GradientRunChoices, environment: Mapping[str, str], target: Path
) -> LoadedRun:
    outputs = run_gradient(["--project", choices.project, "exec-job", "artifact", "list", job.id], environment) or []
    paths = {str(output.get("path")) for output in outputs}
    if RESULTS_ARCHIVE not in paths:
        raise RuntimeError(
            f"Machine set {job.machine_set + 1} uploaded no results ({STATUS_NAMES.get(job.status)}, exit code "
            f"{job.exit_code}). Its last messages were:\n{job_log_tail(job, choices, environment)}"
        )
    target.mkdir(parents=True, exist_ok=True)
    archive = target / RESULTS_ARCHIVE
    run_gradient(
        [
            "--project", choices.project, "exec-job", "artifact", "download", job.id, RESULTS_ARCHIVE,
            "--output-file-path", str(archive), "--replace-existing",
        ],
        environment,
    )
    with tarfile.open(archive) as file:
        file.extractall(target, filter="data")
    archive.unlink()
    run = load_run_folder(target / description.name)
    facts = run.environment.get(str(job.machine_set), {})
    if not facts.get("separate_cpu_cores"):
        raise RuntimeError(f"Machine set {job.machine_set + 1} has no complete results with separate CPU cores.")
    measured = run.description
    return replace(run, description=replace(description, started=measured.started, finished=measured.finished))


async def wait_for_jobs(
    evaluation: str,
    description: RunDescription,
    choices: GradientRunChoices,
    environment: Mapping[str, str],
    count: int,
    timeout_seconds: int,
    directory: Path,
) -> list[LoadedRun | None]:
    """Follow the exec jobs of the evaluation until each one ended, and download the results of each one."""
    queued_until = time.monotonic() + choices.queue_hours * 3600
    started_at: dict[int, float] = {}
    reported: dict[int, int] = {}
    collected: dict[int, LoadedRun | None] = {}
    failed_checks = 0
    while len(collected) < count:
        try:
            jobs = list_jobs(evaluation, choices, environment)
            failed_checks = 0
        except (RuntimeError, OSError) as error:
            failed_checks += 1
            if failed_checks > ALLOWED_FAILED_CHECKS:
                raise RuntimeError(f"The exec jobs of {evaluation} could not be read: {error}") from error
            await asyncio.sleep(SECONDS_BETWEEN_CHECKS)
            continue
        if not jobs:
            state = evaluation_state(evaluation, choices, environment)
            if state != "running":
                raise RuntimeError(f"The evaluation {evaluation} {state} without exec jobs. Check it in Gradient.")
            if time.monotonic() > queued_until:
                raise RuntimeError(f"The evaluation {evaluation} created no exec jobs within {choices.queue_hours:g} hours.")
        for job in jobs:
            if reported.get(job.machine_set) != job.status:
                reported[job.machine_set] = job.status
                extra = f" ({job.message})" if job.message and job.status in FINISHED_STATUSES else ""
                print(f"Machine set {job.machine_set + 1}: {STATUS_NAMES.get(job.status, job.status)}{extra}", flush=True)
            if job.status in RUNNING_STATUSES:
                started_at.setdefault(job.machine_set, time.monotonic())
            if job.machine_set in collected:
                continue
            if job.status in FINISHED_STATUSES:
                try:
                    collected[job.machine_set] = download_results(
                        job, description, choices, environment, directory / str(job.machine_set)
                    )
                except (RuntimeError, OSError, ValueError, tarfile.TarError) as error:
                    print(f"error: Machine set {job.machine_set + 1} is incomplete: {error}", flush=True)
                    collected[job.machine_set] = None
            elif job.machine_set not in started_at and time.monotonic() > queued_until:
                raise RuntimeError(f"Machine set {job.machine_set + 1} did not start within {choices.queue_hours:g} hours.")
            elif job.machine_set in started_at and time.monotonic() - started_at[job.machine_set] > timeout_seconds + 3600:
                raise RuntimeError(f"Machine set {job.machine_set + 1} did not end within an hour after its time limit.")
        if len(collected) < count:
            await asyncio.sleep(SECONDS_BETWEEN_CHECKS)
    return [collected.get(number) for number in range(count)]


def run_benchmarks_on_gradient(
    benchmark: BenchmarkTest, description: RunDescription, choices: GradientRunChoices, folder: Path
) -> LoadedRun:
    size = benchmark.size_of_run(description.size, description.test_mode)
    count = size.machine_sets
    guest = guest_size(benchmark, choices)
    measurements = len(benchmark.tool_labels) * size.inputs_per_machine_set * size.repetitions
    timeout_seconds = job_timeout_seconds(choices.max_runtime_hours, measurements * benchmark.expected_minutes_of_run(description.test_mode))
    environment = gradient_environment(choices)
    print(
        f"About to start {count} exec jobs with {guest.cpus} CPUs, {guest.memory_mb} MB memory and a {guest.disk_mb} MB "
        f"work disk each on {choices.server} in the project {choices.project}, each for up to "
        f"{choices.max_runtime_hours:g} hours.",
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="nix-perf-gradient-") as name:
        directory = Path(name)
        repository = directory / "jobs"
        repository.mkdir()
        write_job_repository(repository, job_flake(description, choices, guest, range(count), timeout_seconds))
        if choices.cache:
            upload_closure_to_cache(repository, choices, environment)
        evaluation = submit_jobs(repository, choices, environment)
        print(f"Evaluation {evaluation} started. Each machine set is one exec job.", flush=True)
        try:
            results = asyncio.run(
                wait_for_jobs(evaluation, description, choices, environment, count, timeout_seconds, directory)
            )
        except BaseException:
            abort_quietly(evaluation, choices, environment)
            raise
        runs = [run for run in results if run is not None]
        if not runs:
            raise RuntimeError("No machine set has results.")
        run = combine_run_results(runs)
        if len(runs) != count:
            run = replace(run, description=replace(run.description, finished=None))
        facts = {"machine_provider": "gradient-exec", "exec_guest_cpus": guest.cpus, "exec_guest_memory_mb": guest.memory_mb}
        environment_facts = {number: {**machine_facts, **facts} for number, machine_facts in run.environment.items()}
        run = replace(run, environment=environment_facts)
        run.write(folder)
        for logs in directory.glob("*/*/logs"):
            shutil.copytree(logs, folder / "logs", dirs_exist_ok=True)
    return run


def pack_results(folder: Path, archive: Path) -> None:
    """Write the results folder as one gzip archive, with the folder name as the top entry."""
    with tarfile.open(archive, "w:gz") as file:
        file.add(folder, arcname=folder.name)
