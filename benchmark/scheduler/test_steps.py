# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def count_built_outputs() -> int:
    test_packages = r"/-(node|graph)-[0-9]+[-x][0-9]+$/p"
    for builder in running_vms_for_machine_name("builder"):
        builder.succeed(f"nix path-info --all | sed -nE '{test_packages}' > /tmp/shared/{builder.name}-packages")
    # Builders copy packages from each other, so each package counts only once.
    return int(client.succeed("sort --unique /tmp/shared/*-packages | wc --lines"))


def count_packages_to_build() -> int:
    size = json.loads(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/graph_size.json"))
    shared_layers = size["sharedBottomLayerCount"]
    packages_per_repository = size["breadth"] * (size["depth"] - shared_layers) + 1
    packages: int = size["breadth"] * shared_layers + len(REPOSITORY_NAMES) * packages_per_repository
    return packages


def prepare(selected_input: str) -> None:
    wait_for_ci_and_builder()
    queue_all_builds()
    assert count_built_outputs() == 0, "The builders have packages of this test before the measurement."


def measure(selected_input: str) -> None:
    packages = count_packages_to_build()
    start = time.monotonic()
    build_evaluated_flakes()
    save_metric_value("milliseconds_per_build", (time.monotonic() - start) * 1000 / packages)


def check(selected_input: str) -> None:
    expected = count_packages_to_build()
    built = count_built_outputs()
    assert built == expected, f"Expected {expected} packages on the builders, but found {built}."
