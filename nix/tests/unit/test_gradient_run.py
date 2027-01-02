# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
import tarfile
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from agent import gradient_run
from agent.benchmark_definition import MachineResources
from agent.gradient_run import (
    RESULTS_ARCHIVE,
    ExecJob,
    GradientRunChoices,
    GuestSize,
    guest_size,
    job_flake,
    job_timeout_seconds,
    pack_results,
    run_benchmarks_on_gradient,
)
from agent.result_folders import LoadedRun, RunSource
from conftest import MakeRun

SECONDS = {"gradient": 1.0, "gradient-duplicate": 1.0, "hydra": 2.0}
CHOICES = GradientRunChoices(
    server="http://gradient.example",
    project="benchmarks",
    system="x86_64-linux",
    flake_url="github:wavelens/nix-perf/0123456789abcdef0123456789abcdef01234567",
    max_runtime_hours=3.0,
    labels=("lab",),
)


class FakeGradient:
    """Answers the `gradient` command line calls of a run: jobs appear, run and end one after another."""

    def __init__(self, run: LoadedRun, tmp_path: Path, broken: int | None = None, missing_archive: int | None = None):
        self.run, self.tmp_path, self.broken, self.missing_archive = run, tmp_path, broken, missing_archive
        self.calls: list[list[str]] = []
        self.polls = 0

    def archive(self, number: int) -> Path:
        own = [item for item in self.run.measurements if item.machine_set == number]
        facts = {str(number): self.run.environment[str(number)]}
        remote = replace(self.run.description, source=RunSource.LOCAL, revision="unknown", commit_time=0)
        folder = self.tmp_path / f"guest-{number}" / self.run.description.name
        replace(self.run, description=remote, measurements=own, environment=facts).write(folder)
        (folder / "logs").mkdir()
        (folder / "logs" / f"{number}.log").write_text("log")
        archive = self.tmp_path / f"guest-{number}" / RESULTS_ARCHIVE
        pack_results(folder, archive)
        return archive

    def __call__(self, arguments: Sequence[str], environment: Any, directory: Path | None = None) -> Any:
        self.calls.append(list(arguments))
        assert environment["GRADIENT_SERVER"] == CHOICES.server
        count = self.run.benchmark.size_with_name(self.run.description.size).machine_sets
        match arguments:
            case ["--project", _, "build", *_]:
                assert directory is not None and (directory / "flake.nix").exists()
                return {"evaluation": "eval-1", "task": "build-request", "commit": "abc"}
            case ["--project", _, "exec-job", "list", "eval-1"]:
                self.polls += 1
                jobs = []
                for number in range(count):  # queued, then measuring for one poll, then ended
                    status = 0 if self.polls <= number else 2 if self.polls == number + 1 else 3
                    if number == self.broken and status == 3:
                        status = 4
                    jobs.append(
                        {
                            "id": f"job-{number}",
                            "entry_point": f"apps.x86_64-linux.machine-set-{number}",
                            "status": status,
                            "program_exit_code": 0 if status == 3 else None,
                            "message": "the program failed" if status == 4 else None,
                        }
                    )
                return jobs
            case ["--project", _, "exec-job", "artifact", "list", job]:
                number = int(job.removeprefix("job-"))
                return [] if number in (self.broken, self.missing_archive) else [{"path": RESULTS_ARCHIVE, "size": 1}]
            case ["--project", _, "exec-job", "artifact", "download", job, gradient_run.RESULTS_ARCHIVE, "--output-file-path", target, *_]:
                Path(target).write_bytes(self.archive(int(job.removeprefix("job-"))).read_bytes())
                return {"path": target}
            case ["--project", _, "evaluation", "abort", "eval-1"]:
                return {}
            case ["--project", _, "cache", "upload", cache, path]:
                return {"cache": cache, "path": path}
        raise AssertionError(f"unexpected gradient call: {arguments}")


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gradient_run, "SECONDS_BETWEEN_CHECKS", 0)
    monkeypatch.setattr(gradient_run, "write_job_repository", lambda directory, flake: (directory / "flake.nix").write_text(flake))
    monkeypatch.setattr(gradient_run, "job_log_tail", lambda *_: "last line")


@pytest.mark.parametrize("broken_machine_set", [None, 1])
def test_run_combines_the_results_of_all_jobs(
    tmp_path: Path, make_run: MakeRun, monkeypatch: pytest.MonkeyPatch, quick: None, broken_machine_set: int | None
) -> None:
    run = make_run(SECONDS, source=RunSource.GRADIENT_TRIAL)
    fake = FakeGradient(run, tmp_path, broken=broken_machine_set)
    monkeypatch.setattr(gradient_run, "run_gradient", fake)
    result = run_benchmarks_on_gradient(run.benchmark, run.description, CHOICES, tmp_path / "run")
    good = {number for number in range(3) if number != broken_machine_set}
    assert result.measurements == [item for item in run.measurements if item.machine_set in good]
    assert (result.description.finished is None) == (broken_machine_set is not None)
    assert {path.name for path in (tmp_path / "run/logs").iterdir()} == {f"{number}.log" for number in good}
    assert all(facts["machine_provider"] == "gradient-exec" for facts in result.environment.values())
    assert all(facts["exec_guest_cpus"] == 4 for facts in result.environment.values())
    assert fake.calls[0][2:5] == ["build", "--background", "--no-link"]
    assert "apps.x86_64-linux.*" in fake.calls[0]
    assert not any("abort" in call for call in fake.calls)
    assert gradient_run.load_run_folder(tmp_path / "run").description.source == RunSource.GRADIENT_TRIAL


def test_job_without_archive_is_incomplete(
    tmp_path: Path, make_run: MakeRun, monkeypatch: pytest.MonkeyPatch, quick: None, capsys: pytest.CaptureFixture[str]
) -> None:
    run = make_run(SECONDS, source=RunSource.GRADIENT_TRIAL)
    monkeypatch.setattr(gradient_run, "run_gradient", FakeGradient(run, tmp_path, missing_archive=2))
    result = run_benchmarks_on_gradient(run.benchmark, run.description, CHOICES, tmp_path / "run")
    assert result.description.finished is None
    assert {item.machine_set for item in result.measurements} == {0, 1}
    assert "Machine set 3 is incomplete" in capsys.readouterr().out


def test_evaluation_is_aborted_after_an_error(
    tmp_path: Path, make_run: MakeRun, monkeypatch: pytest.MonkeyPatch, quick: None
) -> None:
    run = make_run(SECONDS, source=RunSource.GRADIENT_TRIAL)
    fake = FakeGradient(run, tmp_path)
    monkeypatch.setattr(gradient_run, "run_gradient", fake)
    monkeypatch.setattr(gradient_run, "download_results", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        run_benchmarks_on_gradient(run.benchmark, run.description, CHOICES, tmp_path / "run")
    assert ["--project", "benchmarks", "evaluation", "abort", "eval-1"] in fake.calls
    assert not (tmp_path / "run").exists()


def test_closure_is_uploaded_before_the_jobs(
    tmp_path: Path, make_run: MakeRun, monkeypatch: pytest.MonkeyPatch, quick: None
) -> None:
    run = make_run(SECONDS, source=RunSource.GRADIENT_TRIAL)
    fake = FakeGradient(run, tmp_path)
    monkeypatch.setattr(gradient_run, "run_gradient", fake)
    built: list[str] = []

    def fake_nix_build(directory: Path, choices: GradientRunChoices, environment: Any) -> None:
        built.append(choices.system)
        fake(["--project", choices.project, "cache", "upload", str(choices.cache), "/nix/store/runner"], environment)

    monkeypatch.setattr(gradient_run, "upload_closure_to_cache", fake_nix_build)
    run_benchmarks_on_gradient(run.benchmark, run.description, replace(CHOICES, cache="results"), tmp_path / "run")
    assert built == ["x86_64-linux"]
    assert fake.calls[0][2:4] == ["cache", "upload"]
    assert fake.calls[1][2] == "build"


def test_job_flake_declares_every_machine_set(make_run: MakeRun) -> None:
    run = make_run(SECONDS, source=RunSource.GRADIENT_PUBLISHED)
    flake = job_flake(run.description, CHOICES, GuestSize(4, 6144, 16384), range(3), 7200)
    assert flake.count('= job [ "--size"') == 3
    assert f'"--random-value" "{run.description.random_value}" "--machine-set" "2"' in flake
    assert f'"--output" "/work/results/{run.description.name}"' in flake
    assert 'devices = [ "kvm" ];' in flake and "cpus = 4;" in flake and "memoryMb = 6144;" in flake
    assert 'labels = [ "lab" ];' in flake and "timeout = 7200;" in flake
    assert 'benchmark.apps.${system}."scheduler-all-chain".program' in flake
    assert f'inputs.benchmark.url = "{CHOICES.flake_url}";' in flake
    assert "gradient-upload /work/results.tar.gz results.tar.gz" in flake


def test_guest_size_fits_the_virtual_machines(make_run: MakeRun) -> None:
    benchmark = make_run(SECONDS).benchmark
    assert guest_size(benchmark, CHOICES) == GuestSize(4, 6144, 16384)
    assert guest_size(benchmark, replace(CHOICES, cpus=8, memory_mb=8192, disk_mb=1)) == GuestSize(8, 8192, 1)
    with pytest.raises(ValueError, match="plus one for the test driver"):
        guest_size(benchmark, replace(CHOICES, cpus=2))
    with pytest.raises(ValueError, match="MiB"):
        guest_size(benchmark, replace(CHOICES, memory_mb=1024))
    large = {"client": MachineResources(["client1", "client2"], 32, 2048, 8192)}
    assert guest_size(replace(benchmark, machines=large), CHOICES).cpus == 66


def test_job_time_limits() -> None:
    assert job_timeout_seconds(3.0, 60) == 10800
    with pytest.raises(ValueError, match="at least 1.5 hours"):
        job_timeout_seconds(1.0, 60)


def test_pack_results_keeps_the_folder_name(tmp_path: Path) -> None:
    folder = tmp_path / "2026-01-01-scheduler-chain"
    (folder / "logs").mkdir(parents=True)
    (folder / "run.json").write_text("{}")
    (folder / "logs" / "a.log").write_text("log")
    pack_results(folder, tmp_path / "results.tar.gz")
    with tarfile.open(tmp_path / "results.tar.gz") as archive:
        assert sorted(archive.getnames()) == [folder.name, f"{folder.name}/logs", f"{folder.name}/logs/a.log", f"{folder.name}/run.json"]


def test_list_jobs_reads_summaries(monkeypatch: pytest.MonkeyPatch) -> None:
    summaries = [
        {"id": "b", "entry_point": "apps.x86_64-linux.machine-set-1", "status": "Running", "program_exit_code": None},
        {"id": "a", "entry_point": "apps.x86_64-linux.machine-set-0", "status": 3, "program_exit_code": 0, "message": None},
        {"id": "c", "entry_point": "apps.x86_64-linux.other", "status": 3},
    ]
    monkeypatch.setattr(gradient_run, "run_gradient", lambda *_: json.loads(json.dumps(summaries)))
    assert gradient_run.list_jobs("eval-1", CHOICES, {}) == [ExecJob(0, "a", 3, 0, None), ExecJob(1, "b", 2, None, None)]


def test_exec_jobs_leave_out_the_same_tools(make_run: MakeRun) -> None:
    run = make_run(SECONDS, source=RunSource.GRADIENT_PUBLISHED)
    assert "--without-tool" not in job_flake(run.description, CHOICES, GuestSize(4, 6144, 16384), range(3), 7200)
    without = replace(run.description, without_tools=("gradient", "nix"))
    flake = job_flake(without, CHOICES, GuestSize(4, 6144, 16384), range(3), 7200)
    assert flake.count('"--without-tool" "gradient" "--without-tool" "nix" ];') == 3


def test_exec_jobs_of_a_test_mode_run_measure_in_the_test_mode(make_run: MakeRun) -> None:
    run = make_run(SECONDS, source=RunSource.GRADIENT_TRIAL)
    assert "--test-mode" not in job_flake(run.description, CHOICES, GuestSize(4, 6144, 16384), range(3), 7200)
    flake = job_flake(replace(run.description, test_mode=True), CHOICES, GuestSize(4, 6144, 16384), range(3), 7200)
    assert flake.count('"--test-mode" ];') == 3
