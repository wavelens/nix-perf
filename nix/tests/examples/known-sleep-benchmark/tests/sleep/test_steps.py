# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def prepare(selected_input: str) -> None:
    client.succeed("sleep 0")


def measure(selected_input: str) -> None:
    with save_elapsed_seconds("seconds"):
        run_tool()


def check(selected_input: str) -> None:
    client.succeed("true")
