# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from dataclasses import dataclass

COMMIT_TIMEOUT_SECONDS = 900
BUILD_ATTEMPT_LOG = "/run/build-attempts"
BUILDER_WITH_MOST_CORES = "builder3"
REPOSITORY_WITH_REQUIRED_SYSTEM_FEATURE = "memory-per-core"


@dataclass
class BuildAttempt:
    package: str
    builder: str
    cores: int
    start: int
    end: int | None


@dataclass
class CommitResult:
    error: str | None
    scheduler_timed_out: bool
    attempts: list[BuildAttempt]
    killed_processes: int

    @property
    def built(self) -> bool:
        return self.error is None

    def describe(self) -> str:
        if not self.attempts:
            return f"No builder started a package.\n{self.error}"
        attempts = [
            f"{attempt.package} on {attempt.builder} with {attempt.cores} cores: {'not finished' if attempt.end is None else 'built'}"
            for attempt in sorted(self.attempts, key=lambda attempt: attempt.start)
        ]
        killed = f"Linux ended {self.killed_processes} processes because the memory was full."
        timeout = [f"The scheduler had no result after {COMMIT_TIMEOUT_SECONDS} seconds."] if self.scheduler_timed_out else []
        return "\n".join([*attempts, killed, *timeout])


def read_build_attempts() -> list[BuildAttempt]:
    attempts: list[BuildAttempt] = []
    for builder in running_vms_for_machine_name("builder"):
        builder.require_unit_state("build-process-log.service")
        running: dict[str, BuildAttempt] = {}
        for line in builder.succeed(f"cat {BUILD_ATTEMPT_LOG}").splitlines():
            package, event, seconds, cores = line.split()
            if event == "start":
                running[package] = BuildAttempt(package, builder.name, int(cores), int(seconds), None)
                attempts.append(running[package])
            elif package in running:
                running[package].end = int(seconds)
    return attempts


def count_killed_processes() -> int:
    return sum(
        int(builder.succeed("grep '^oom_kill ' /proc/vmstat").split()[1])
        for builder in running_vms_for_machine_name("builder")
    )


def build_commit(repository_name: str) -> CommitResult:
    killed_before = count_killed_processes()
    for builder in running_vms_for_machine_name("builder"):
        builder.succeed(f": > {BUILD_ATTEMPT_LOG}")
    start = time.monotonic()
    error = None
    try:
        evaluate_and_build_flake(repository_name, COMMIT_TIMEOUT_SECONDS)
    except ToolFailure as failure:
        error = str(failure)
    timed_out = error is not None and time.monotonic() - start >= COMMIT_TIMEOUT_SECONDS
    result = CommitResult(error, timed_out, read_build_attempts(), count_killed_processes() - killed_before)
    print(f"{repository_name}:\n{result.describe()}")
    if not timed_out:
        is_start_required = SUPPORTS_CUSTOM_SYSTEM_FEATURES or repository_name != REPOSITORY_WITH_REQUIRED_SYSTEM_FEATURE
        assert result.attempts or not is_start_required, f"No builder started a package of {repository_name}: {error}"
        assert result.built or result.killed_processes > 0 or not (result.attempts or is_start_required), f"{repository_name} failed with enough memory: {error}"
    return result


def build_new_version(repository_name: str) -> CommitResult:
    commit_new_input(repository_name, ["input"])
    return build_commit(repository_name)


def join_commit_build_attempts(results: list[CommitResult]) -> str | None:
    return "\n\n".join(result.describe() for result in results) or None


def save_feature_result(feature: str, results: list[CommitResult], is_successful: Callable[[CommitResult], bool]) -> None:
    error = join_commit_build_attempts([result for result in results if not is_successful(result)])
    built_after_retry = [result for result in results if result.killed_processes > 0]
    save_feature_support(feature, error, None if error else join_commit_build_attempts(built_after_retry))


def has_built(result: CommitResult) -> bool:
    return result.built


def has_enough_memory(result: CommitResult) -> bool:
    return result.built and result.killed_processes == 0


def has_used_most_cores(result: CommitResult) -> bool:
    return result.built and all(attempt.builder == BUILDER_WITH_MOST_CORES for attempt in result.attempts)


def has_built_in_parallel(result: CommitResult) -> bool:
    built = [(attempt.start, attempt.end) for attempt in result.attempts if attempt.end is not None]
    return result.built and any(sum(start <= moment < end for start, end in built) > 1 for moment, _ in built)


def repositories_with_prefix(prefix: str) -> list[str]:
    return [name for name in REPOSITORY_NAMES if name.startswith(prefix)]


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()


def measure(selected_input: str) -> None:
    save_feature_result("fewer-cores", [build_commit("memory-per-core")], has_built)
    save_feature_result("remembered-memory-per-core", [build_new_version("memory-per-core")], has_enough_memory)
    large = repositories_with_prefix("large-")
    save_feature_result("one-fitting-builder", [build_commit(name) for name in large], has_built)
    save_feature_result("new-large-version", [build_new_version(name) for name in large], has_enough_memory)
    for name in repositories_with_prefix("medium-"):
        build_commit(name)
    save_feature_result("parallel-builds", [build_commit("all-medium")], has_built_in_parallel)
    cpu_heavy = repositories_with_prefix("cpu-heavy-")
    for name in cpu_heavy:
        build_commit(name)
    save_feature_result("most-cores", [build_new_version(name) for name in cpu_heavy], has_used_most_cores)


def check(selected_input: str) -> None:
    pass
