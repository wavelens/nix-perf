# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def start_build_service(repository_name: str, command: str) -> None:
    unit = f"nix-perf-build-{repository_name}"
    download_newest_commit = f"nix flake prefetch --refresh {FLAKE_URLS[repository_name]} > /dev/null"
    server.succeed(
        f"systemctl stop {unit} 2> /dev/null || true",
        f"systemctl reset-failed {unit} 2> /dev/null || true",
        # Like in a terminal, helper processes survive the main process and a shutdown first stops the build.
        f"systemd-run --quiet --remain-after-exit --unit={unit}"
        " --property=After=multi-user.target --property=SuccessExitStatus=1"
        " --setenv=HOME=/root --setenv=PATH=/run/current-system/sw/bin"
        f" /bin/sh -c {shlex.quote(f'{download_newest_commit} && {command}')}",
    )


def get_cancel_function(repository_names: list[str]) -> Callable[[], Any]:
    units = [f"nix-perf-build-{name}.service" for name in repository_names]
    processes = [int(server.succeed(f"systemctl show --property=MainPID --value {unit}")) for unit in units]
    assert all(processes), f"A build ended before its cancellation: {processes}"
    # Ctrl+C in a terminal also sends the signal to the whole process group.
    return lambda: server.succeed(shlex.join(["kill", "-INT", "--", *(f"-{process}" for process in processes)]))


def wait_until_commits_succeed(repository_names: list[str]) -> None:
    for name in repository_names:
        show_state = f"systemctl show nix-perf-build-{name}.service --value --property"
        wait_for_condition(lambda command=show_state: server.succeed(f"{command}=SubState").strip() != "running")
        status = server.succeed(f"{show_state}=ExecMainStatus").strip()
        assert status == "0", f"The build command of {name} ended with exit status {status}."
