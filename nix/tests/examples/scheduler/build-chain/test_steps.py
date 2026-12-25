# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def prepare(selected_input: str) -> None:
    wait_for_ci_and_builder()
    queue_all_builds()


def measure(selected_input: str) -> None:
    with save_elapsed_seconds("seconds"):
        build_evaluated_flakes()


def check(selected_input: str) -> None:
    successful = count_successful_builds()
    assert successful == 2, f"Expected 2 successful builds, but found {successful}."
