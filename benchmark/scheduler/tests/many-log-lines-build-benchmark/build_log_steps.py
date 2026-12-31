# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

BUILD_TIMEOUT_SECONDS = 1200


def read_log_size() -> dict[str, int]:
    size: dict[str, int] = json.loads(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/printed-lines/log_size.json"))
    return size


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    for name in REPOSITORY_NAMES:
        evaluate_and_build_flake(name, BUILD_TIMEOUT_SECONDS)
        commit_new_input(name, ["input"])


def measure(selected_input: str) -> None:
    size = read_log_size()
    lines = size["packageCount"] * size["linesPerPackage"]
    milliseconds = {}
    server_cpu_milliseconds = {}
    # The logs of the last flake stay readable for the check.
    for name in ("discarded-lines", "printed-lines"):
        sync_and_wait_for_vms_idle([server])
        cpu_start = read_vm_cpu_time_ms(server)
        start = time.monotonic()
        evaluate_and_build_flake(name, BUILD_TIMEOUT_SECONDS)
        milliseconds[name] = (time.monotonic() - start) * 1000
        sync_and_wait_for_vms_idle([server], count_steady_cpu_as_idle=False)
        server_cpu_milliseconds[name] = read_vm_cpu_time_ms(server) - cpu_start
    for metric, results in (
        ("microseconds_per_log_line", milliseconds),
        ("server_cpu_microseconds_per_log_line", server_cpu_milliseconds),
    ):
        save_metric_value(metric, (results["printed-lines"] - results["discarded-lines"]) * 1000 / lines)


def check(selected_input: str) -> None:
    size = read_log_size()
    repository = f"{REPOSITORIES_DIRECTORY}/printed-lines"
    job = client.succeed(f"nix eval --raw {repository}#hydraJobs.job.drvPath")
    packages = client.succeed(f"nix-store --query --references {job}").split()
    assert len(packages) == size["packageCount"], f"The flake has {len(packages)} packages with logs."
    for package in packages:
        lines = int(server.succeed(f"{build_log_command(package)} | grep --count ' Building CXX object '"))
        assert lines == size["linesPerPackage"], f"The log of {package} has only {lines} lines."

