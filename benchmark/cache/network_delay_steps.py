# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def count_round_trips(command_ms_by_delay: dict[int, float]) -> float:
    (short_delay, short_ms), (long_delay, long_ms) = sorted(command_ms_by_delay.items())
    return (long_ms - short_ms) / (long_delay - short_delay)
