# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import argparse
import asyncio
import json
import os
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, replace
from pathlib import Path
from subprocess import CalledProcessError
from typing import Self

from botocore.exceptions import BotoCoreError, ClientError, WaiterError

from agent.aws_ami_upload import get_or_upload_nixos_image
from agent.aws_run import MACHINE_TYPES, REGIONS, AwsRunChoices, run_benchmarks_on_rented_machines
from agent.benchmark_definition import BenchmarkTest, definition_without_tools
from agent.gradient_run import GradientRunChoices, own_nix_system, pack_results, run_benchmarks_on_gradient
from agent.local_run import RunChoices, current_time, new_run_name, run_benchmark
from agent.official_run_rules import (
    OFFICIAL_STOP_TOOL_AFTER_FAILURES,
    check_official_run_rules,
    check_run_follows_official_rules,
)
from agent.public_random_value import (
    fetch_round_signature,
    round_number_after_commit,
    time_of_round,
    verify_round_signature,
)
from agent.result_folders import (
    RunDescription,
    RunSource,
    copy_results_to_tool_folders,
    copy_run_to_local_results,
    load_run_folder,
    LoadedRun,
    combine_runs_in_tool_folders,
    write_results_to_tool_folders,
)
from agent.virtual_machines import measure_with_shell
from website.build_website import build_website, load_benchmark_types
from website.run_report import write_run_html_report


@dataclass(frozen=True)
class NixAppEnv:
    name: str
    revision: str
    commit_time: int
    source_path: str

    @classmethod
    def load(cls) -> Self:
        values = {name: os.environ.get(f"NIX_PERF_{name}", "") for name in ("APP", "REVISION", "COMMIT_TIME", "SOURCE")}
        return cls(
            values["APP"] or "unknown", values["REVISION"] or "unknown", int(values["COMMIT_TIME"] or 0), values["SOURCE"]
        )


def parse_random_value(text: str) -> bytes:
    value = bytes.fromhex(text)
    if len(value) != 32:
        raise argparse.ArgumentTypeError("the random value must have 64 hexadecimal digits")
    return value


def positive_number(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("the number must be 1 or higher")
    return value


def number_from_zero(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("the number must be 0 or higher")
    return value


def stop_tool_after_failures_of_run(arguments: argparse.Namespace) -> int | None:
    chosen: int | None = arguments.stop_tool_after_failures
    if arguments.test_mode:
        if chosen:
            raise ValueError("The test mode measures every tool once per machine set, so --stop-tool-after-failures has no effect.")
        return None
    if chosen is None:
        return OFFICIAL_STOP_TOOL_AFTER_FAILURES if arguments.official_results else None
    return chosen or None


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nix-perf", description="Measures Nix tools and compares them.")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", prog=os.environ.get("NIX_PERF_APP"), help="Run a test for one or all tools.")
    run.add_argument("definition", type=Path, help=argparse.SUPPRESS)
    run.add_argument("--size", help="How much to measure: single, small, full or a size of the test. The default is small.")
    run.add_argument("--output", type=Path, help="New folder for the results. The default is a folder in local-results.")
    run.add_argument("--parallel", type=positive_number, help="Number of measurements at the same time. The default is 1.")
    run.add_argument("--interactive", metavar="TOOL", help="Start the machines of this tool and open a Python shell to control them.")
    run.add_argument("--machine-set", type=int, action="append", help="Only measure the machine set with this number.")
    run.add_argument(
        "--without-tool",
        action="append",
        default=[],
        metavar="TOOL",
        help="Leave this tool out of a run of all tools. The results state it. Repeat the option for more tools.",
    )
    run.add_argument("--random-value", type=parse_random_value, help="Value with 64 hexadecimal digits that selects the inputs and the order.")
    run.add_argument(
        "--test-mode",
        action="store_true",
        help="Check that the whole run works instead of measuring: one input and one measurement per tool in every machine set of "
        "the size, with the short time limit and the small packages of the test. The default size is single. The values are "
        "not benchmark results and can't be published. With --official-results, the run also passes all checks of official "
        "results.",
    )
    run.add_argument(
        "--stop-tool-after-failures",
        type=number_from_zero,
        metavar="N",
        help="After N failed measurements of a tool in a row in a machine set, record its other measurements there as failed "
        f"without measuring them. 0 measures everything. The default is {OFFICIAL_STOP_TOOL_AFTER_FAILURES} with "
        "--official-results and 0 otherwise.",
    )

    remote = run.add_argument_group("Remote machines", "Measure on AWS or on the exec workers of a Gradient instance.")
    remote.add_argument(
        "--max-runtime",
        type=float,
        default=24.0,
        metavar="HOURS",
        help="Maximum runtime for each machine set or exec job in hours, including replacement machines. This also limits the cost. "
        "The default is 24.",
    )
    remote.add_argument("--official-results", action="store_true", help="Follow all rules for results on the website.")

    aws = run.add_argument_group("AWS")
    aws.add_argument("--aws", action="store_true", help="Rent machines on AWS, run there and terminate them.")
    aws.add_argument("--aws-machine", choices=sorted(MACHINE_TYPES), default="c6gd.metal", help="Machine type to rent.")
    aws.add_argument(
        "--aws-spot",
        action="store_true",
        help="Rent spot machines. They cost less, but AWS can take them away. "
        "The run then measures the machine set again from the start on a new machine.",
    )
    aws.add_argument("--aws-region", choices=REGIONS, default=REGIONS[0], help="AWS region in which to rent the machines.")
    aws.add_argument(
        "--aws-image",
        metavar="ID",
        help="ID of the NixOS image for the machines. The default is the newest official image.",
    )

    gradient = run.add_argument_group(
        "Gradient", "Run each machine set as an exec job with KVM. Needs the gradient command line tool and an API key."
    )
    gradient.add_argument("--gradient", action="store_true", help="Run on the exec workers of a Gradient instance.")
    gradient.add_argument(
        "--gradient-server", metavar="URL", default=os.environ.get("GRADIENT_SERVER"), help="Server URL. The default is GRADIENT_SERVER."
    )
    gradient.add_argument(
        "--gradient-token-file", type=Path, metavar="FILE", help="File with the API key. The default is GRADIENT_TOKEN."
    )
    gradient.add_argument("--gradient-project", metavar="NAME", help="Project whose exec workers run the jobs.")
    gradient.add_argument("--gradient-task", metavar="TASK", help="Task to submit the jobs to. The default is the build request task.")
    gradient.add_argument(
        "--gradient-system", metavar="SYSTEM", help="Nix system of the exec workers, like x86_64-linux. The default is this machine's."
    )
    gradient.add_argument(
        "--gradient-flake",
        metavar="URL",
        help="Flake with the benchmark that the server evaluates. The default is github:wavelens/nix-perf/<commit>.",
    )
    gradient.add_argument(
        "--gradient-cache",
        metavar="NAME",
        help="Build the job program here and upload its closure to this cache of the project, so the workers build nothing.",
    )
    gradient.add_argument("--gradient-cpus", type=positive_number, metavar="N", help="CPUs of each exec job. The default fits the test.")
    gradient.add_argument("--gradient-memory", type=positive_number, metavar="MB", help="Memory of each exec job in MB.")
    gradient.add_argument("--gradient-disk", type=positive_number, metavar="MB", help="Work disk of each exec job in MB.")
    gradient.add_argument("--gradient-labels", nargs="+", default=[], metavar="LABEL", help="Labels the exec workers must have.")
    gradient.add_argument(
        "--gradient-queue-hours",
        type=float,
        default=48.0,
        metavar="HOURS",
        help="How long an exec job may wait for a worker before the run fails. The default is 48.",
    )

    report = commands.add_parser("report", help="Write the report of a results folder again.")
    report.add_argument("folder", type=Path)

    copy = commands.add_parser("copy-results", help="Copy the results of a run into the benchmark folder. The website shows them.")
    copy.add_argument("folder", type=Path)
    copy.add_argument("benchmark_directory", type=Path, nargs="?", default=Path("benchmark"))

    pack = commands.add_parser("pack-results", help="Write a results folder as one archive. Exec jobs upload it.")
    pack.add_argument("folder", type=Path)
    pack.add_argument("archive", type=Path)

    upload = commands.add_parser(
        "upload-aws-image", prog="upload-aws-image", help="Copy the newest NixOS image into your AWS account."
    )
    upload.add_argument("--aws-region", choices=REGIONS, required=True, help="AWS region to receive the image.")
    upload.add_argument(
        "--aws-machine", choices=sorted(MACHINE_TYPES), default="c6gd.metal", help="Machine type the image has to fit."
    )

    website = commands.add_parser("website", help="Build the website from the results of all tools.")
    website.add_argument("benchmark_types", type=Path, help="JSON file with all tools and tests, written by Nix.")
    website.add_argument("benchmark_directory", type=Path)
    website.add_argument("output", type=Path)
    website.add_argument("--preview", type=Path, action="append", default=[], help="Also show this results folder.")
    return parser


def verify_public_commit(app: NixAppEnv) -> None:
    command = ["nix", "--extra-experimental-features", "nix-command flakes", "flake", "metadata", "--json"]
    reply = subprocess.run([*command, f"github:wavelens/nix-perf/{app.revision}"], capture_output=True, text=True)
    if reply.returncode:
        raise ValueError(f"The commit {app.revision} is not on GitHub: {reply.stderr.strip()[-500:]}")
    public = json.loads(reply.stdout)
    if (public["path"], public["lastModified"]) != (app.source_path, app.commit_time):
        raise ValueError(
            f"The code and commit {app.revision} on GitHub don't match. Official results require an unchanged published commit."
        )


def add_official_random_value(description: RunDescription, benchmark: BenchmarkTest, app: NixAppEnv) -> RunDescription:
    check_official_run_rules(description, benchmark)
    verify_public_commit(app)
    random_round = round_number_after_commit(app.commit_time)
    remaining = time_of_round(random_round) - time.time()
    if remaining > 0:
        raise ValueError(f"The random value of this commit becomes public in {remaining / 3600:.1f} hours.")
    signature = fetch_round_signature(random_round)
    return replace(
        description,
        random_value=verify_round_signature(random_round, signature).hex(),
        random_round=random_round,
        random_signature_hex=signature.hex(),
    )


EXIT_CODE_BROKEN_RUN = 1
EXIT_CODE_FAILED_MEASUREMENTS = 2


class MeasurementsFailed(Exception):
    """The run is complete and its results are saved, but some of its measurements failed."""


TEST_MODE_PREFIX = "test-mode-"
TEST_MODE_NOTE = "TEST MODE: the values of this run are not benchmark results and can't be published."


def rehearse_publication(run: LoadedRun, official: bool) -> None:
    """Pass the results of a run in the test mode through the steps of a publication, in a folder that is deleted."""
    with tempfile.TemporaryDirectory(prefix="nix-perf-test-mode-") as name:
        benchmark_directory = Path(name)
        for tool in run.benchmark.tools:
            (benchmark_directory / run.benchmark.type / "tools" / tool).mkdir(parents=True)
        write_results_to_tool_folders(run, benchmark_directory)
        [combined] = combine_runs_in_tool_folders(benchmark_directory)
        if list(combined.measurements) != list(run.measurements):
            raise ValueError("The results in the tool folders differ from the measured results.")
        if not combined.is_complete:
            raise ValueError("The results don't contain exactly the planned measurements.")
        combined.compare_tools()
        if official:
            check_run_follows_official_rules(combined)


def print_test_mode_summary(run: LoadedRun) -> None:
    print(TEST_MODE_NOTE)
    for tool in run.benchmark.tool_labels:
        failures = [item.failure for item in run.measurements if item.tool == tool and item.failure is not None]
        count = sum(item.tool == tool for item in run.measurements)
        first_line = failures[0].splitlines()[0][:300] if failures else ""
        print(f"  {tool}: {f'FAILED {len(failures)} of {count}: {first_line}' if failures else f'ok ({count})'}")


def run_command(arguments: argparse.Namespace) -> None:
    without_tools = tuple(sorted(set(arguments.without_tool)))
    benchmark = BenchmarkTest.parse(definition_without_tools(arguments.definition.read_text(), without_tools))
    test_mode: bool = arguments.test_mode
    if arguments.interactive:
        if arguments.interactive not in benchmark.tools:
            raise ValueError(f"Unknown tool {arguments.interactive}. Known tools: {', '.join(sorted(benchmark.tools))}")
        start_program = benchmark.tools[arguments.interactive].start_program
        measure_with_shell(start_program, benchmark.possible_inputs[0], test_mode)
        return
    remote = arguments.aws or arguments.gradient
    if arguments.aws and arguments.gradient:
        raise ValueError("Choose --aws or --gradient, not both.")
    if arguments.official_results and not remote:
        raise ValueError("Official results need --aws or --gradient.")
    stop_tool_after_failures = stop_tool_after_failures_of_run(arguments)
    if arguments.official_results and arguments.random_value:
        raise ValueError("Official results always use the random round that follows from the commit time.")
    if remote and (arguments.parallel or arguments.machine_set is not None):
        raise ValueError("--parallel and --machine-set do not work together with --aws or --gradient.")
    if arguments.gradient and not (arguments.gradient_server and arguments.gradient_project):
        raise ValueError("--gradient needs --gradient-server (or GRADIENT_SERVER) and --gradient-project.")
    size = arguments.size or ("single" if test_mode else "small")
    folder = arguments.output or Path("local-results") / ((TEST_MODE_PREFIX if test_mode else "") + new_run_name(benchmark))
    if folder.exists():
        raise ValueError(f"The folder {folder} already exists.")
    app = NixAppEnv.load()
    random_value = arguments.random_value or secrets.token_bytes(32)
    if test_mode:
        print(TEST_MODE_NOTE, flush=True)
    if remote:
        # A run in the test mode never has the source of official results, also if it passes all of their checks.
        official_source = arguments.official_results and not test_mode
        if arguments.aws:
            source = RunSource.AWS_PUBLISHED if official_source else RunSource.AWS_TRIAL
        else:
            source = RunSource.GRADIENT_PUBLISHED if official_source else RunSource.GRADIENT_TRIAL
        description = RunDescription(
            name=folder.name,
            source=source,
            size=size,
            random_value=random_value.hex(),
            revision=app.revision,
            commit_time=app.commit_time,
            app=app.name,
            started=current_time(),
            without_tools=without_tools,
            test_mode=test_mode,
            stop_tool_after_failures=stop_tool_after_failures,
        )
        if arguments.official_results:
            description = add_official_random_value(description, benchmark, app)
        if arguments.aws:
            aws_choices = AwsRunChoices(
                arguments.aws_machine,
                arguments.max_runtime,
                app.source_path,
                arguments.aws_region,
                arguments.aws_image,
                arguments.aws_spot,
            )
            run = run_benchmarks_on_rented_machines(benchmark, description, aws_choices, folder)
        else:
            gradient_choices = GradientRunChoices(
                server=arguments.gradient_server,
                project=arguments.gradient_project,
                system=arguments.gradient_system or own_nix_system(),
                flake_url=arguments.gradient_flake or f"github:wavelens/nix-perf/{app.revision}",
                max_runtime_hours=arguments.max_runtime,
                token_file=arguments.gradient_token_file,
                task=arguments.gradient_task,
                cache=arguments.gradient_cache,
                cpus=arguments.gradient_cpus,
                memory_mb=arguments.gradient_memory,
                disk_mb=arguments.gradient_disk,
                labels=tuple(arguments.gradient_labels),
                queue_hours=arguments.gradient_queue_hours,
            )
            run = run_benchmarks_on_gradient(benchmark, description, gradient_choices, folder)
    else:
        choices = RunChoices(
            size=size,
            random_value=random_value,
            parallel_measurements=arguments.parallel or 1,
            machine_sets=arguments.machine_set,
            revision=app.revision,
            commit_time=app.commit_time,
            app=app.name,
            without_tools=without_tools,
            test_mode=test_mode,
            stop_tool_after_failures=stop_tool_after_failures,
        )
        run = run_benchmark(arguments.definition.read_text(), folder, choices)
    write_run_html_report(run, folder / "index.html")
    print(f"Report: {(folder / 'index.html').resolve()}")
    if test_mode:
        print_test_mode_summary(run)
    if run.description.finished is None:
        raise ValueError("This run stopped early, so measurements are missing.")
    if test_mode:
        rehearse_publication(run, arguments.official_results)
        print("The results passed the steps of a publication. Nothing was published.")
    failed = sum(measurement.failure is not None for measurement in run.measurements)
    if failed:
        raise MeasurementsFailed(
            f"{failed} of {len(run.measurements)} measurements failed. The run is complete. The logs are in {folder / 'logs'}."
        )


def stop_on_terminal_closed(*_: object) -> None:
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    nowhere = os.open(os.devnull, os.O_WRONLY)
    for stream in (sys.stdout, sys.stderr):
        os.dup2(nowhere, stream.fileno())
    raise KeyboardInterrupt


def main() -> None:
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    if signal.getsignal(signal.SIGHUP) != signal.SIG_IGN:
        signal.signal(signal.SIGHUP, stop_on_terminal_closed)
    arguments = create_parser().parse_args()
    try:
        match arguments.command:
            case "run":
                run_command(arguments)
            case "report":
                write_run_html_report(load_run_folder(arguments.folder), arguments.folder / "index.html")
            case "pack-results":
                pack_results(arguments.folder, arguments.archive)
            case "copy-results":
                run = load_run_folder(arguments.folder)
                if run.description.source.is_published:
                    print(*copy_results_to_tool_folders(run, arguments.benchmark_directory), sep="\n")
                else:
                    print(copy_run_to_local_results(run, arguments.benchmark_directory))
            case "upload-aws-image":
                image = get_or_upload_nixos_image(arguments.aws_machine, arguments.aws_region)
                print(f"Pass this image to a benchmark with --aws-region {arguments.aws_region} --aws-image {image}")
            case "website":
                benchmark_types = load_benchmark_types(arguments.benchmark_types)
                build_website(benchmark_types, arguments.benchmark_directory, arguments.output, arguments.preview)
    except* MeasurementsFailed as failed:
        for failure in failed.exceptions:
            print(f"error: {failure}", file=sys.stderr)
        sys.exit(EXIT_CODE_FAILED_MEASUREMENTS)
    except* (ValueError, OSError, RuntimeError, CalledProcessError, BotoCoreError, ClientError, WaiterError) as group:
        for error in group.exceptions:
            print(f"error: {error}", file=sys.stderr)
        sys.exit(EXIT_CODE_BROKEN_RUN)
    except* (KeyboardInterrupt, asyncio.CancelledError):
        sys.exit("Stopped.")


if __name__ == "__main__":
    main()
