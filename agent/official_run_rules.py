# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from agent.benchmark_definition import BenchmarkTest
from agent.public_random_value import round_number_after_commit, verify_round_signature
from agent.result_folders import LoadedRun, RunDescription, check_run_is_no_test_mode_run


# An official run stops measuring a tool in a machine set after this many failed measurements in a row, unless
# --stop-tool-after-failures says otherwise. The results record the number and every measurement that was left out.
OFFICIAL_STOP_TOOL_AFTER_FAILURES = 5


def check_official_run_rules(description: RunDescription, benchmark: BenchmarkTest) -> None:
    if not description.has_full_commit_hash:
        raise ValueError("Official results need committed code.")
    all_tools_app = f"{benchmark.type}-all-{benchmark.test}"
    single_tool_apps = [f"{benchmark.type}-{tool}-{benchmark.test}" for tool in sorted(benchmark.tools)]
    allowed_apps = {all_tools_app, *(single_tool_apps if len(single_tool_apps) == 1 else ())}
    if description.app not in allowed_apps:
        raise ValueError(
            "Official results need all tools or a single tool. "
            f"Run {all_tools_app} or {single_tool_apps[0]} instead."
        )
    measured = sorted(set(description.without_tools) & set(benchmark.tools))
    if measured:
        raise ValueError(f"The run {description.name} left out {', '.join(measured)}, but its definition still has them.")
    if description.without_tools and description.app != all_tools_app:
        raise ValueError(f"Only a run of all tools can leave tools out. Run {all_tools_app} instead.")
    if description.size != "full":
        raise ValueError("Official results need --size full.")


def check_run_for_official_results(run: LoadedRun) -> None:
    check_run_is_no_test_mode_run(run.description)
    check_run_follows_official_rules(run)


def check_run_follows_official_rules(run: LoadedRun) -> None:
    """The checks of official results. A run in the test mode can pass them, but nothing publishes it."""
    benchmark, description = run.benchmark, run.description
    check_official_run_rules(description, benchmark)
    random_round = round_number_after_commit(description.commit_time)
    random_value = verify_round_signature(random_round, bytes.fromhex(description.random_signature_hex or ""))
    if (description.random_round, description.random_value) != (random_round, random_value.hex()):
        raise ValueError(
            f"The random value for {description.name} doesn't come from the public random round for its commit time."
        )

    machine_sets = {str(number) for number in range(benchmark.size_with_name(description.size).machine_sets)}
    if set(run.environment) != machine_sets or not run.matches_planned_measurements:
        raise ValueError(f"{description.name} does not contain exactly the planned measurements.")
    if not all(facts["separate_cpu_cores"] and facts["parallel_measurements"] == 1 for facts in run.environment.values()):
        raise ValueError(
            f"In {description.name}, virtual machines shared CPU cores or multiple measurements ran at the same time."
        )
