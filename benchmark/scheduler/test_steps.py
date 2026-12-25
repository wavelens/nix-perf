# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def count_built_outputs() -> int:
    test_packages = r"/-(node|graph)-[0-9]+[-x][0-9]+$/p"
    for builder in running_vms_for_machine_name("builder"):
        builder.succeed(f"nix path-info --all | sed -nE '{test_packages}' > /tmp/shared/{builder.name}-packages")
    # Builders copy packages from each other, so each package counts only once.
    return int(client.succeed("sort --unique /tmp/shared/*-packages | wc --lines"))


def prepare(selected_input: str) -> None:
    wait_for_ci_and_builder()
    assert count_built_outputs() == 0, "The builders already have packages of this test."


def measure(selected_input: str) -> None:
    with save_elapsed_seconds("seconds"):
        build_flake_jobs()


def check(selected_input: str) -> None:
    size = json.loads(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/{REPOSITORY_NAMES[0]}/graph_size.json"))
    expected = len(REPOSITORY_NAMES) * (size["breadth"] * size["depth"] + 1)
    built = count_built_outputs()
    assert built == expected, f"Expected {expected} packages on the builders, but found {built}."
