# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def count_built_outputs() -> int:
    # The served flake of the test is a store path on the builders too (…-mirror-8-flake); it is not a built package.
    mirror_packages = r"/-mirror-[0-9]+-flake$/d; /-mirror-[0-9]+-[0-9]+$/p"
    for machine in running_vms_for_machine_name(PACKAGE_STORE_MACHINE_KIND):
        machine.succeed(f"nix path-info --all | sed -nE '{mirror_packages}' > /tmp/shared/{machine.name}-packages")
    # Builders copy packages from each other, so each package counts only once.
    return int(client.succeed("sort --unique /tmp/shared/*-packages | wc --lines"))


def count_packages_to_build() -> int:
    mirror = json.loads(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/mirror.json"))
    return len(REPOSITORY_NAMES) * int(mirror["derivations"])


evaluation_milliseconds = 0.0


def prepare(selected_input: str) -> None:
    global evaluation_milliseconds
    server.wait_until_succeeds("curl --fail --silent https://client/nix-cache-info", timeout=60)
    wait_for_ci_and_builder()
    set_builder_builds_enabled(False)
    start = time.monotonic()
    queue_all_builds()
    evaluation_milliseconds = (time.monotonic() - start) * 1000
    assert count_built_outputs() == 0, "Packages of this test exist before the measurement."


def measure(selected_input: str) -> None:
    packages = count_packages_to_build()
    start = time.monotonic()
    build_evaluated_flakes()
    build_milliseconds = (time.monotonic() - start) * 1000
    save_metric_value("seconds_total", build_milliseconds / 1000)
    save_metric_value("milliseconds_per_build", build_milliseconds / packages)
    save_metric_value(
        "milliseconds_per_build_including_evaluation", (evaluation_milliseconds + build_milliseconds) / packages
    )


def check(selected_input: str) -> None:
    expected = count_packages_to_build()
    built = count_built_outputs()
    assert built == expected, f"Expected {expected} mirror packages, but found {built}."
