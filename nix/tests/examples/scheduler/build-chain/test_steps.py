# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def prepare(selected_input: str) -> None:
    wait_for_ci_and_builder()


def measure(selected_input: str) -> None:
    with save_elapsed_seconds("seconds"):
        build_flake_jobs()


def check(selected_input: str) -> None:
    successful = count_successful_builds()
    assert successful == 2, f"Expected 2 successful builds, but found {successful}."
