# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def start_build_service(repository_name: str, command: str) -> None:
    server.succeed(
        # Like in a terminal, helper processes survive the main process and a shutdown first stops the build.
        f"systemd-run --quiet --remain-after-exit --unit=nix-perf-build-{repository_name}"
        " --property=After=multi-user.target --property=SuccessExitStatus=1"
        " --setenv=HOME=/root --setenv=PATH=/run/current-system/sw/bin"
        f" /bin/sh -c {shlex.quote(command)}",
    )


def get_cancel_function(repository_names: list[str]) -> Callable[[], Any]:
    units = [f"nix-perf-build-{name}.service" for name in repository_names]
    processes = [int(server.succeed(f"systemctl show --property=MainPID --value {unit}")) for unit in units]
    assert all(processes), f"A build ended before its cancellation: {processes}"
    # Ctrl+C in a terminal also sends the signal to the whole process group.
    return lambda: server.succeed(shlex.join(["kill", "-INT", "--", *(f"-{process}" for process in processes)]))
