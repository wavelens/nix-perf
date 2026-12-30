# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def measure(selected_input: str) -> None:
    chain_settings = json.loads(client.succeed(f"cat {REPOSITORIES_DIRECTORY}/flake1/chains.json"))
    milliseconds = measure_milliseconds_between_build_starts(
        chain_settings["textKiBPerChain"], chain_settings["buildsPerChain"]
    )
    save_metric_value("milliseconds_per_build_large_text", milliseconds[max(milliseconds)])
    save_metric_value("milliseconds_per_build_small_text", milliseconds[min(milliseconds)])


def check(selected_input: str) -> None:
    pass
