# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

PACKAGE_STORE_MACHINE_KIND = "builder"
SUPPORTS_CUSTOM_SYSTEM_FEATURES = True
MIN_ACTIVE_BUILD_SLOT_SHARE = 1
NSH_CONF = "/etc/nix/nsh.conf"
BUILD_DIRECTORY = "/var/lib/nix-perf-builds"
# The plugin runs one Slurm job per derivation it is asked for, and every job reserves a builder. A flake with one
# job builds that job. Every other flake builds this derivation, which depends on all of its jobs: one job reserves
# one builder for the whole commit, the plugin asks that builder in one request which jobs it already has and builds
# only the others there. Its output lists the outputs of the jobs, so the copy back to the server brings them along.
# It requires the system features of all jobs, so Slurm reserves a builder that has them.
ALL_JOBS_NAME = "all-jobs"
ALL_JOBS_DERIVATION = (
    "derivation {"
    f' name = "{ALL_JOBS_NAME}";'
    " inherit (builtins.head jobs) system;"
    " inherit jobs;"
    " requiredSystemFeatures = builtins.attrNames (builtins.groupBy (feature: feature)"
    " (builtins.concatMap (job: job.requiredSystemFeatures or [ ]) jobs));"
    ' passAsFile = [ "jobs" ];'
    ' builder = "/bin/sh";'
    " args = [ \"-c\" ''while read -r line || [ -n \"$line\" ]; do echo \"$line\"; done < \"$jobsPath\" > \"$out\"'' ];"
    " }"
)

grey_havens_outputs: list[str] = []


def builder_names() -> list[str]:
    return [builder.name for builder in running_vms_for_machine_name("builder")]


def set_builder_builds_enabled(enabled: bool) -> None:
    state = "RESUME" if enabled else "DRAIN"
    server.succeed(f"scontrol update NodeName={','.join(builder_names())} State={state} Reason=benchmark")


def node_states() -> list[str]:
    return server.succeed("sinfo --noheader --Node --format=%t").split()


def finished_builds() -> list[str]:
    return server.succeed(f"ls {BUILD_DIRECTORY}/*/status 2>/dev/null || true").split()


def wait_for_slurm_services() -> None:
    server.wait_for_unit("slurmdbd.service")
    server.wait_for_open_port(6819)
    server.wait_for_unit("slurmctld.service")
    server.wait_for_unit("slurmrestd.service")
    server.wait_for_open_port(6820)


def wait_for_ci_and_builder() -> None:
    wait_for_slurm_services()
    # The plugin reads the state of its jobs from the accounting daemon, which
    # knows them once the controller has registered the cluster.
    server.wait_until_succeeds("sacctmgr --noheader --parsable2 list cluster format=cluster | grep -q .")
    for builder in running_vms_for_machine_name("builder"):
        builder.wait_for_unit("slurmd.service")
        builder.wait_for_unit("nix-daemon.socket")
        server.wait_until_succeeds(f"nix store info --store ssh-ng://{builder.name}")
    wait_for_condition(lambda: node_states() == ["idle"] * len(builder_names()))

    # The running controller creates the token, so NixOS can't write the complete settings.
    token = server.succeed("scontrol token lifespan=infinite").split("=", 1)[1].strip()
    server.succeed(
        "mkdir -p /root/nsh",
        f"cp --dereference /etc/nix/nsh-settings.conf {NSH_CONF}",
        f"echo slurm-jwt-token = {shlex.quote(token)} >> {NSH_CONF}",
    )


def build_expression(url: str) -> str:
    jobs = f'builtins.attrValues (builtins.getFlake "{url}").hydraJobs'
    one_job = "builtins.head jobs"
    return f"let jobs = {jobs}; in if builtins.length jobs == 1 then {one_job} else {ALL_JOBS_DERIVATION}"


def slurm_build_command(url: str) -> str:
    expression = shlex.quote(build_expression(url))
    return f"nix build --impure --no-link --print-out-paths --log-format raw --store nsh:// --eval-store auto --expr {expression}"


def build_command(name: str, url: str) -> str:
    directory = f"{BUILD_DIRECTORY}/{name}"
    return (
        f"mkdir -p {directory} && {slurm_build_command(url)} > {directory}/outputs 2> {directory}/log;"
        f" status=$?; [ $status = 0 ] || tail -n 30 {directory}/log; echo $status > {directory}/status; exit $status"
    )


def start_flake_build(repository_name: str) -> None:
    start_build_service(repository_name, build_command(repository_name, FLAKE_URLS[repository_name]))


def wait_until_commits_are_queued(repository_names: list[str]) -> None:
    logs = " ".join(f"{BUILD_DIRECTORY}/{name}/log" for name in repository_names)

    def count_known_commits() -> int:
        # The plugin lists the packages of a commit only after its Slurm job has a builder.
        commits_with_builder = server.succeed(f"grep --files-with-matches '^planned ' {logs} || true").split()
        return len(commits_with_builder) + server.succeed("squeue --noheader --format=%t").split().count("PD")

    wait_for_condition(lambda: count_known_commits() == len(repository_names))


def queue_all_builds() -> None:
    wait_for_condition(lambda: not server.succeed("squeue --noheader").strip())
    server.succeed(f"rm -rf {BUILD_DIRECTORY}")

    def count_waiting_jobs() -> int:
        finished = finished_builds()
        assert not finished, f"a build ended before the release of the builders: {read_build_logs()}"
        states = server.succeed("squeue --noheader --format=%t").split()
        assert all(state == "PD" for state in states), f"a job started before the release of the builders: {states}"
        return len(states)

    for expected_jobs, name in enumerate(REPOSITORY_NAMES, start=1):
        server.succeed(f"nix flake prefetch --refresh {FLAKE_URLS[name]}")
        start_flake_build(name)
        wait_for_condition(lambda expected=expected_jobs: count_waiting_jobs() == expected)


def read_build_logs() -> str:
    return server.succeed(f"tail -n 30 {BUILD_DIRECTORY}/*/log 2>/dev/null || true")


def build_evaluated_flakes() -> None:
    set_builder_builds_enabled(True)
    wait_for_condition(lambda: len(finished_builds()) == len(REPOSITORY_NAMES))
    print(read_build_logs())
    grey_havens_outputs.clear()
    for name in REPOSITORY_NAMES:
        status = server.succeed(f"cat {BUILD_DIRECTORY}/{name}/status").strip()
        assert status == "0", f"The whole-graph build of {name} ended with exit status {status}."
        for output in server.succeed(f"cat {BUILD_DIRECTORY}/{name}/outputs").split():
            grey_havens_outputs.extend(job_outputs(output))


def release_and_wait_for_failures() -> None:
    set_builder_builds_enabled(True)
    wait_for_condition(lambda: len(finished_builds()) == len(REPOSITORY_NAMES), longest_pause_seconds=0.2)


def count_waiting_packages() -> int:
    plans = server.succeed(f"grep --no-filename '^planned ' {BUILD_DIRECTORY}/*/log").splitlines()
    failing_packages_and_all_jobs_derivations = 2 * len(REPOSITORY_NAMES)
    return sum(int(plan.split()[2]) for plan in plans) - failing_packages_and_all_jobs_derivations


def job_outputs(output: str) -> list[str]:
    if output.endswith(f"-{ALL_JOBS_NAME}"):
        return server.succeed(f"nix-store --query --references {output}").split()
    return [output]


def count_successful_builds() -> int:
    return len(grey_havens_outputs)


def enable_local_builds_and_wait_for_ci() -> None:
    server.succeed("/run/current-system/specialisation/server-builds-packages/bin/switch-to-configuration test")


def continue_flake_build_after_server_restart(repository_name: str) -> None:
    wait_for_slurm_services()
    start_flake_build(repository_name)


def evaluate_and_build_flake(repository_name: str, timeout_seconds: int) -> None:
    server.succeed(f"nix flake prefetch --refresh {FLAKE_URLS[repository_name]}")
    command = f"{slurm_build_command(FLAKE_URLS[repository_name])} 2>&1"
    status, output = server.execute(command, timeout=dt.timedelta(seconds=timeout_seconds))
    if status != 0:
        raise ToolFailure(output or f"exit status {status}")


def build_log_command(derivation: str) -> str:
    logs = " || ".join(f"ssh {name} nix log {derivation} 2> /dev/null" for name in builder_names())
    return f"{{ {logs}; }}"


def check_packages_listed(store_paths: list[str]) -> None:
    server.succeed(f"nix-store --check-validity {shlex.join(store_paths)}")


def verify_delivered_package(store_path: str) -> None:
    server.succeed(f"nix-store --verify-path {store_path}")
