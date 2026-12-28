# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

FAILURE_TIMES_FILE = "/run/failure-uptime-seconds"


def read_failure_settings() -> dict[str, Any]:
    settings: dict[str, Any] = json.loads(
        client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/failure_settings.json")
    )
    return settings


def start_recording_failure_times() -> None:
    # The brackets keep pgrep from finding this script.
    is_running = f"pgrep --full '[s]leep {read_failure_settings()['secondsUntilFailure']}; exit 1' > /dev/null"
    script = f"""
        while true; do
          until {is_running}; do sleep 0.01; done
          while {is_running}; do sleep 0.01; done
          read -r uptime _ < /proc/uptime
          echo $uptime >> {FAILURE_TIMES_FILE}
        done
    """
    builder.succeed(
        "systemd-run --quiet --collect --unit=record-failure-times --setenv=PATH=/run/current-system/sw/bin"
        f" /run/current-system/sw/bin/bash -c {shlex.quote(script)}"
    )


def prepare(selected_input: str) -> None:
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    set_builder_builds_enabled(False)
    queue_all_builds()
    start_recording_failure_times()
    sync_and_wait_for_vms_idle([server])


def measure(selected_input: str) -> None:
    release_and_wait_for_failures()
    end_seconds = float(builder.succeed("cat /proc/uptime").split()[0])
    failure_seconds = [float(line) for line in builder.succeed(f"cat {FAILURE_TIMES_FILE}").splitlines()]
    print(f"The package failed at {failure_seconds}, the scheduler reported the result at {end_seconds} seconds.")
    [failure] = failure_seconds
    save_metric_value("dependency_failure_to_commit_failure_ms", (end_seconds - failure) * 1000)


def check(selected_input: str) -> None:
    waiting_packages = count_waiting_packages()
    expected = read_failure_settings()["dependentCount"]
    assert waiting_packages == expected, f"{waiting_packages} packages waited instead of {expected}."
    [machine] = running_vms_for_machine_name(PACKAGE_STORE_MACHINE_KIND)
    built = [path for path in machine.succeed("nix path-info --all").splitlines() if not path.endswith(".drv")]
    built_dependents = [path for path in built if "-dependent-package-" in path]
    assert not built_dependents, f"The builder built packages that depend on the failed package: {built_dependents[:3]}"
