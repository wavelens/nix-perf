# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

from contextlib import ExitStack

SETTINGS_FILE = f"{REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/uneven_builder_load_settings.json"
FAST_GBIT_PER_SECOND = 1
PREPARATION_BUILD_TIMEOUT_SECONDS = 1800
# Gradient reads the transfer times of its builders from earlier builds at most every 300 seconds.
SECONDS_AFTER_WARM_UP = 330
NETWORK_SAMPLES = "/run/network-samples"

network_limits = ExitStack()
measured_attempts: list[BuildAttempt] = []


def read_settings() -> dict[str, Any]:
    settings: dict[str, Any] = json.loads(client.succeed(f"cat {SETTINGS_FILE}"))
    return settings


@contextmanager
def limit_server_bandwidth(slow_host: str, slow_gbit_per_second: float) -> Generator[None]:
    address = server.succeed(f"getent hosts {slow_host}").split()[0]
    server.succeed(
        "tc qdisc add dev eth1 root handle 1: htb default 10",
        f"tc class add dev eth1 parent 1: classid 1:10 htb rate {FAST_GBIT_PER_SECOND}gbit burst 1mb",
        f"tc class add dev eth1 parent 1: classid 1:20 htb rate {slow_gbit_per_second}gbit burst 1mb",
        f"tc filter add dev eth1 parent 1: protocol ip flower dst_ip {address} classid 1:20",
    )
    yield
    server.succeed("tc qdisc delete dev eth1 root")


def limit_networks(settings: dict[str, Any]) -> None:
    slow_builder = settings["slowLinkBuilder"]
    for vm in [client, *running_vms_for_machine_name("builder")]:
        if vm.name == slow_builder:
            slow_network = slow_vm_network(vm, settings["slowLinkDelayMs"], settings["slowLinkGbitPerSecond"])
            network_limits.enter_context(slow_network)
        else:
            network_limits.enter_context(limit_vm_bandwidth(vm, FAST_GBIT_PER_SECOND))
    network_limits.enter_context(limit_server_bandwidth(slow_builder, settings["slowLinkGbitPerSecond"]))


def read_network_bytes(vm: Any) -> int:
    statistics_directory = "/sys/class/net/eth1/statistics"
    received, sent = vm.succeed(f"cat {statistics_directory}/rx_bytes {statistics_directory}/tx_bytes").split()
    return int(received) + int(sent)


def start_network_samples(vm: Any) -> None:
    command = (
        "export PATH=/run/current-system/sw/bin;"
        " while true; do echo $(date +%s.%N) $(cat /sys/class/net/eth1/statistics/rx_bytes); sleep 0.2; done"
        f" > {NETWORK_SAMPLES}"
    )
    vm.succeed(f"systemd-run --unit=network-samples /run/current-system/sw/bin/bash -c {shlex.quote(command)}")


def received_bytes_between(vm: Any, begin: float, end: float) -> int:
    lines = [line.split() for line in vm.succeed(f"cat {NETWORK_SAMPLES}").splitlines()]
    samples = [(float(fields[0]), int(fields[1])) for fields in lines if len(fields) == 2]
    bytes_at_begin = [received for seconds, received in samples if seconds <= begin][-1]
    bytes_at_end = next((received for seconds, received in samples if seconds >= end), samples[-1][1])
    return bytes_at_end - bytes_at_begin


def measure_final_step(settings: dict[str, Any], attempts: list[BuildAttempt]) -> None:
    final = min(
        (attempt for attempt in attempts if attempt.package == settings["finalPackage"]),
        key=lambda attempt: attempt.start,
    )
    inputs_built = min(
        attempt.end for attempt in attempts if attempt.package == settings["lastInput"] and attempt.end is not None
    )
    [builder] = [vm for vm in running_vms_for_machine_name("builder") if vm.name == final.builder]
    received = received_bytes_between(builder, inputs_built, final.start)

    # Only for the log: the inputs that this builder built or used before. Some tools delete them again.
    used_inputs: set[str] = set()
    for attempt in attempts:
        if attempt.builder == final.builder and attempt.start < final.start and attempt.package != final.package:
            used_inputs.update([attempt.package, *settings["dependenciesByPackage"].get(attempt.package, [])])
    if final.builder == settings["loadedBuilder"]:
        used_inputs.update(name for name in settings["finalInputs"] if name.startswith("large-dependency-"))
    known_inputs = [name for name in settings["finalInputs"] if name in used_inputs]
    print(
        f"The final package ran on {final.builder}, which had built or used {len(known_inputs)}"
        f" of its {len(settings['finalInputs'])} inputs before: {known_inputs}"
    )

    save_metric_value("final_step_wait_seconds", max(final.start - inputs_built, 0.01))
    save_metric_value("final_step_received_mebibytes", max(received, 1024) / 2**20)


def run_scheduled_events(start: float, events: list[tuple[float, Callable[[], None]]]) -> None:
    for delay, run_event in sorted(events, key=lambda event: event[0]):
        time.sleep(max(0, start + delay - time.time()))
        run_event()


def log_build_summary(attempts: list[BuildAttempt], heavy_packages: set[str], start: float, seconds: float) -> None:
    for builder in running_vms_for_machine_name("builder"):
        slots = int(builder.succeed("nproc"))
        built = [attempt for attempt in attempts if attempt.builder == builder.name]
        heavy = [attempt for attempt in built if attempt.package in heavy_packages]
        used_seconds = sum((attempt.end or start + seconds) - attempt.start for attempt in built)
        first_start = round(min(attempt.start for attempt in built) - start, 1) if built else None
        print(
            f"{builder.name}: {len(built)} builds, {len(heavy)} of them with a large dependency,"
            f" first start after {first_start} seconds,"
            f" {used_seconds / (slots * seconds):.0%} of the build slots in use"
        )
    package_count = len({attempt.package for attempt in attempts})
    print(f"{len(attempts)} builds for {package_count} packages, {seconds:.0f} seconds in total")


def prepare(selected_input: str) -> None:
    settings = read_settings()
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    evaluate_and_build_flake("large-dependencies", PREPARATION_BUILD_TIMEOUT_SECONDS)
    limit_networks(settings)
    evaluate_and_build_flake("warm-up", PREPARATION_BUILD_TIMEOUT_SECONDS)
    time.sleep(SECONDS_AFTER_WARM_UP)
    set_vm_clocks_to_host(running_vms_for_machine_name("builder"))
    sync_and_wait_for_vms_idle(machines_qemu)


def measure(selected_input: str) -> None:
    settings = read_settings()
    push_delays: dict[str, float] = settings["commitPushDelaysByRepo"]
    heavy_packages = set(settings["heavyPackages"])
    [slow_builder] = [vm for vm in running_vms_for_machine_name("builder") if vm.name == settings["slowLinkBuilder"]]

    # A later version can add events that connect or disconnect a builder during the builds.
    events: list[tuple[float, Callable[[], None]]] = [
        (delay, partial(start_flake_build, name)) for name, delay in push_delays.items()
    ]
    for builder in running_vms_for_machine_name("builder"):
        start_network_samples(builder)
    with network_limits:
        bytes_before = read_network_bytes(slow_builder)
        start = time.time()
        run_scheduled_events(start, events)
        wait_until_commits_succeed(list(push_delays))
        seconds = time.time() - start
        slow_network_bytes = read_network_bytes(slow_builder) - bytes_before

    measured_attempts[:] = [attempt for attempt in read_build_attempts() if attempt.start >= start]
    log_build_summary(measured_attempts, heavy_packages, start, seconds)
    measure_final_step(settings, measured_attempts)
    for builder in running_vms_for_machine_name("builder"):
        builder.succeed("systemctl stop network-samples.service")

    # These builders have a fast network, but need a copy of a large dependency before they can help.
    waiting_builders = [
        vm.name
        for vm in running_vms_for_machine_name("builder")
        if vm.name not in (settings["loadedBuilder"], settings["slowLinkBuilder"])
    ]
    first_heavy_build_seconds = [
        min(
            (
                attempt.start - start
                for attempt in measured_attempts
                if attempt.builder == name and attempt.package in heavy_packages
            ),
            default=seconds,
        )
        for name in waiting_builders
    ]
    print(f"Seconds until the first build with a large dependency on {waiting_builders}: {first_heavy_build_seconds}")

    built_packages = {attempt.package for attempt in measured_attempts}
    save_metric_value("commit_build_span_over_best_time", seconds / settings["bestSeconds"])
    other_packages = heavy_packages | set(settings["lightPackages"])
    first_ends: dict[str, float] = {}
    for attempt in measured_attempts:
        if attempt.package in other_packages and attempt.end is not None:
            first_ends[attempt.package] = min(attempt.end, first_ends.get(attempt.package, attempt.end))
    save_metric_value(
        "other_commits_build_span_over_best_time",
        (max(first_ends.values()) - start) / settings["otherCommitsBestSeconds"],
    )
    save_metric_value("seconds_until_builders_without_dependencies_build", max(first_heavy_build_seconds))
    save_metric_value("builds_per_package", len(measured_attempts) / len(built_packages))
    # The connection to the scheduler alone already moves some data, so the value is never 0.
    save_metric_value("slow_network_mebibytes", max(slow_network_bytes, 1024) / 2**20)


def check(selected_input: str) -> None:
    settings = read_settings()
    expected_packages = {*settings["heavyPackages"], *settings["lightPackages"], *settings["systemPackages"]}
    missing_packages = expected_packages - {attempt.package for attempt in measured_attempts}
    assert not missing_packages, f"No builder built these packages during the measurement: {sorted(missing_packages)}"
