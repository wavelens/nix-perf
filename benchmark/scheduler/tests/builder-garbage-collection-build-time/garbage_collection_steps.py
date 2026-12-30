# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import statistics

GC_LOG = "/run/garbage-collection-log"
GC_STATUS_FILE = "/run/garbage-collection-status"
GC_STOP_FILE = "/run/garbage-collection-stop"


def create_unused_store_paths(name: str) -> None:
    [builder] = running_vms_for_machine_name("builder")
    create_path = f'number: builtins.toFile "unused-{name}-${{toString number}}" "{name}"'
    expression = f"builtins.genList ({create_path}) {UNUSED_PATH_COUNT}"
    builder.succeed(
        f"nix-instantiate --eval --strict --read-write-mode --expr {shlex.quote(expression)} > /dev/null"
    )


@contextmanager
def background_gc_on_builder(commit_name: str) -> Generator[None]:
    [builder] = running_vms_for_machine_name("builder")
    builder.succeed(f"rm --force {GC_STATUS_FILE} {GC_STOP_FILE}")
    collect_garbage = f"nix-store --gc --max-freed {DELETED_PATHS_PER_RUN * len(commit_name)}"
    repeat = f"(set -e; until test -e {GC_STOP_FILE}; do {collect_garbage}; done) &> {GC_LOG}; echo $? > {GC_STATUS_FILE}"
    start_background_script(builder, "collect-garbage", repeat, GC_LOG)
    builder.wait_until_succeeds(f"grep --quiet \"^deleting '/nix/store/\" {GC_LOG}", timeout=300)
    yield
    builder.succeed(f"touch {GC_STOP_FILE}")
    builder.wait_until_succeeds(f"test -s {GC_STATUS_FILE}", timeout=300)
    status = builder.succeed(f"cat {GC_STATUS_FILE}").strip()
    assert status == "0", f"The garbage collector failed: {builder.succeed(f'tail --lines=20 {GC_LOG}')}"
    show_counts = f"grep --count 'store paths deleted' {GC_LOG}; grep --count \"^deleting '\" {GC_LOG}"
    show_counts += f"; grep --count \"^deleting '/nix/store/[a-z0-9]*-{commit_name}-.*-{commit_name}'\" {GC_LOG} || true"
    runs, deleted_paths, deleted_results = builder.succeed(show_counts).split()
    print(f"{commit_name}: {runs} runs deleted {deleted_paths} paths, {deleted_results} of them results of the commit")


def commit_build_attempts(commit_name: str) -> list[BuildAttempt]:
    return [attempt for attempt in read_build_attempts() if attempt.package.startswith(f"{commit_name}-")]


def build_commit_seconds(commit_name: str) -> float:
    start = time.monotonic()
    evaluate_and_build_flake(commit_name, COMMIT_TIMEOUT_SECONDS)
    return time.monotonic() - start


def build_commit_during_gc(commit_name: str) -> tuple[float, int]:
    with background_gc_on_builder(commit_name):
        try:
            seconds = build_commit_seconds(commit_name)
        except ToolFailure as failure:
            raise ToolFailure(
                f"The commit wasn't built while the garbage collector ran on the builder: {str(failure)[-1000:]}"
            ) from failure
    return seconds, len(commit_build_attempts(commit_name))


def build_commit_before_gc(commit_name: str) -> float:
    seconds = build_commit_seconds(commit_name)
    build_count, package_count = len(commit_build_attempts(commit_name)), len(read_package_paths(commit_name))
    assert build_count == package_count, f"The builder started {build_count} builds for {package_count} packages."
    [builder] = running_vms_for_machine_name("builder")
    builder.succeed("nix-store --gc &> /dev/null")
    return seconds


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    build_commit_before_gc("warm-up")


def measure(selected_input: str) -> None:
    gc_results: list[tuple[float, int]] = []
    seconds_without_gc: list[float] = []
    for round_number in range(1, ROUND_COUNT + 1):
        cases = ["with-gc", "without-gc"]
        for case in cases if round_number % 2 else reversed(cases):
            commit_name = f"round{round_number}-{case}"
            create_unused_store_paths(commit_name)
            sync_and_wait_for_vms_idle(machines_qemu)
            if case == "with-gc":
                gc_results.append(build_commit_during_gc(commit_name))
            else:
                seconds_without_gc.append(build_commit_before_gc(commit_name))
    print(f"Seconds and builds during garbage collection: {gc_results}, seconds without: {seconds_without_gc}")
    gc_seconds, build_counts = zip(*gc_results, strict=True)
    save_metric_value("build_commit_gc_seconds", statistics.median(gc_seconds))
    save_metric_value("build_commit_without_gc_seconds", statistics.median(seconds_without_gc))
    save_metric_value("build_commit_gc_build_count", statistics.mean(build_counts))


def check(selected_input: str) -> None:
    pass
