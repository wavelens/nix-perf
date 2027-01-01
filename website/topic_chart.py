# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import math
import re
import textwrap
from collections.abc import Mapping, Sequence
from html import escape
from typing import Literal

from website.render_pages import PAGE_FILES
from website.topic_aggregates import TopicColumn, TopicTable

EDGE = 16
PANEL_WIDTH = 404
PANEL_GAP = 24
WIDTH = 2 * EDGE + 2 * PANEL_WIDTH + PANEL_GAP
AXIS_START = 112
AXIS_END = 344
ROW_HEIGHT = 18
BAR_HEIGHT = 10
TICK_TEXT_WIDTH = 42
FOOTER_LINE_CHARACTERS = 138
COLORS = ("text", "quiet", "edge", "supported", "partly-supported", "unsupported")
FEATURE_NAME_WIDTH = 352
FEATURE_NAME_CHARACTERS = 50
FEATURE_MARKS = {
    "yes": '<path d="M-5 0l3.5 3.5 6.5-8" class="supported"/>',
    "partly": '<path d="M-5 0l3.5 3.5 6.5-8" class="partly-supported"/>',
    "no": '<path d="M-4-6l8 8m0-8l-8 8" class="unsupported"/>',
    "": '<path d="M-4-2h8" class="axis"/>',
}


def page_colors(names: Sequence[str]) -> tuple[str, str]:
    """The light and the dark values of colors of the website, as CSS declarations. The chart has no other colors."""
    style = (PAGE_FILES / "style.css").read_text()
    found = {name: values for name, *values in re.findall(r"--([\w-]+): light-dark\((#\w+), (#\w+)\);", style)}
    # The marks of the features have the colors of the feature tables, which are no variables.
    found |= {
        name: values for name, *values in re.findall(r"\.([\w-]+) \{ color: light-dark\((#\w+), (#\w+)\); \}", style)
    }
    light = "".join(f"--{name}:{found[name][0]};" for name in names)
    dark = "".join(f"--{name}:{found[name][1]};" for name in names)
    return light, dark


def axis_doublings(ratios: Sequence[float]) -> tuple[int, int]:
    """The powers of two at both ends of the logarithmic axis. The axis always has 1 and at least one line after it."""
    lowest = math.floor(math.log2(min(ratios)) + 1e-9)
    highest = math.ceil(math.log2(max(ratios)) - 1e-9)
    return min(lowest, 0), max(highest, 1)


def bar_path(start: float, end: float, top: float) -> str:
    """A bar with a square end at the line of 1 and a round end at its number."""
    radius = min(4.0, abs(end - start) / 2)
    turn = radius if end > start else -radius
    sweep = 1 if end > start else 0
    return (
        f"M{start:.1f} {top}H{end - turn:.1f}a{radius} {radius} 0 0 {sweep} {turn} {radius}"
        f"V{top + BAR_HEIGHT - radius}a{radius} {radius} 0 0 {sweep} {-turn} {radius}H{start:.1f}Z"
    )


def tick_text(doublings: int) -> str:
    return f"{2**doublings}×" if doublings >= 0 else f"1/{2**-doublings}×"


def feature_matrix(
    features: Sequence[tuple[str, Mapping[str, str]]], tools: Sequence[str], top: float
) -> tuple[list[str], float, str]:
    """One row per feature and one column per tool, with a mark for "yes", "partly", "no" and "" (not checked).

    Another text, such as "2 of 3" successful measurements, stands there as it is.
    Returns the parts of the image, the position below them and the same content as text.
    """
    column = (WIDTH - 2 * EDGE - FEATURE_NAME_WIDTH) / len(tools)
    centers = [EDGE + FEATURE_NAME_WIDTH + column * (number + 0.5) for number in range(len(tools))]
    parts = [f'<text x="{EDGE}" y="{top + 16}" class="topic">Features</text>']
    parts += [
        f'<text x="{x:.1f}" y="{top + 16}" class="quiet tick">{escape(tool)}</text>'
        for tool, x in zip(tools, centers, strict=True)
    ]
    y = top + 24
    described = []
    for label, states in features:
        parts.append(f'<path d="M{EDGE} {y}H{WIDTH - EDGE}" class="line"/>')
        lines = textwrap.wrap(label, FEATURE_NAME_CHARACTERS)
        parts += [
            f'<text x="{EDGE}" y="{y + 15 + ROW_HEIGHT * number}">{escape(line)}</text>'
            for number, line in enumerate(lines)
        ]
        for tool, x in zip(tools, centers, strict=True):
            state = states.get(tool, "")
            if state in FEATURE_MARKS:
                parts.append(f'<g transform="translate({x:.1f} {y + 13})">{FEATURE_MARKS[state]}</g>')
            else:
                parts.append(f'<text x="{x:.1f}" y="{y + 15}" class="tick partly">{escape(state)}</text>')
        checked = ", ".join(f"{tool} {states[tool]}" for tool in tools if states.get(tool))
        described.append(f"{label}: {checked}.")
        y += ROW_HEIGHT * len(lines) + 6
    return parts, y + 14, f"Features: {' '.join(described)}"


def topic_chart_svg(
    heading: str,
    table: TopicTable,
    tools: Sequence[str],
    colors: Literal["light", "dark"] | None = None,
    features: Sequence[tuple[str, Mapping[str, str]]] = (),
) -> str | None:
    """The chart of one summary by topic: two topics side by side, each with one bar per tool on a logarithmic axis.

    The bars start at 1, the number of the baseline tool or of the best tool. None if no topic has a number.
    tools has every tool of the benchmark type in the order of the pages, which gives each tool its color.
    Without colors the chart follows the light or dark setting of the viewer.
    features has the rows of the feature tables of the benchmark type, which stand below the topics.
    """
    topics = [topic for topic in table.topics if topic.has_numbers]
    if not topics:
        return None
    all_cells = [cell for topic in topics for cell in topic.cells.values()]
    cells = [cell for cell in all_cells if cell.ratio is not None]
    # The note of failed tests needs room after the number.
    axis_end = AXIS_END - (50 if any(cell.failure_note for cell in cells) else 0)
    lowest, highest = axis_doublings(
        [
            number
            for cell in cells
            if cell.ratio is not None
            for number in (cell.ratio, *(cell.lowest_and_highest or ()))
        ]
    )
    line_distance = (axis_end - AXIS_START) / (highest - lowest)
    tick_step = math.ceil(TICK_TEXT_WIDTH / line_distance)

    def position(doublings: float) -> float:
        return AXIS_START + line_distance * (doublings - lowest)

    def panel(topic: TopicColumn, left: float, top: float) -> tuple[list[str], str]:
        rows_top = top + 40
        rows_bottom = rows_top + ROW_HEIGHT * len(tools)
        note = " (vs. the best tool)" if table.baseline_tool and topic.compared_with_best_tool else ""
        parts = [
            f'<text x="0" y="{top + 16}" class="topic">{escape(topic.name)}<tspan class="quiet note">{note}</tspan></text>'
        ]
        for doublings in range(lowest, highest + 1):
            x = position(doublings)
            kind = "axis" if doublings == 0 else "line"
            parts.append(f'<path d="M{x:.1f} {rows_top - 3}V{rows_bottom + 3}" class="{kind}"/>')
            if doublings % tick_step == 0:
                parts.append(f'<text x="{x:.1f}" y="{top + 33}" class="quiet tick">{tick_text(doublings)}</text>')
        values = []
        for number, tool in enumerate(tools, start=1):
            cell = topic.cells[tool]
            row_top = rows_top + ROW_HEIGHT * (number - 1)
            text_y = row_top + 13
            parts.append(f'<text x="0" y="{text_y}" class="quiet">{escape(tool)}</text>')
            failure_note = cell.failure_note.removesuffix(" tests")
            failed = f'<tspan class="quiet footer"> {escape(failure_note)}</tspan>' if failure_note else ""
            if cell.ratio is None:
                text = failure_note or cell.text
                parts.append(f'<text x="{position(0) + 6:.1f}" y="{text_y}" class="quiet">{escape(text)}</text>')
            else:
                end = position(math.log2(cell.ratio))
                # A tool with 1 has no length. It keeps a short mark on the line, so it differs from a tool without number.
                start, end = (
                    (position(0) - 1.5, position(0) + 1.5) if abs(end - position(0)) < 3 else (position(0), end)
                )
                text_start = max(start, end)
                parts.append(f'<path d="{bar_path(start, end, row_top + 4)}" fill="var(--tool-{number})"/>')
                if cell.lowest_and_highest:
                    lower, upper = (position(math.log2(value)) for value in cell.lowest_and_highest)
                    middle = row_top + 4 + BAR_HEIGHT / 2
                    kind = "range" if cell.note_is_lowest_and_highest_test else "interval"
                    ends = f"M{lower:.1f} {middle - 3}v6M{upper:.1f} {middle - 3}v6"
                    parts.append(f'<path d="M{lower:.1f} {middle}H{upper:.1f}" class="{kind}"/>')
                    parts.append(f'<path d="{ends}" class="interval"/>')
                    text_start = max(text_start, upper)
                mark = f' class="{cell.mark}"' if cell.mark else ""
                parts.append(f'<text x="{text_start + 6:.1f}" y="{text_y}"{mark}>{escape(cell.text)}{failed}</text>')
            notes = ", ".join(note for note in (cell.note, cell.failure_note) if note)
            values.append(f"{tool} {cell.text}{f' ({notes})' if notes else ''}")
        return [f'<g transform="translate({left} 0)">', *parts, "</g>"], f"{topic.name}{note}: {', '.join(values)}."

    reference = table.baseline_tool or "the best tool"
    title = f"{heading} Benchmark"
    better = "Left of 1× is better. " if lowest < 0 else "Shorter is better. "
    subtitle = f"Summary by topic: times worse than {reference}. {better}Each line doubles the number."
    parts = [
        f'<text x="{EDGE}" y="28" class="title">{escape(title)}</text>',
        f'<text x="{EDGE}" y="47" class="quiet">{escape(subtitle)}</text>',
    ]
    described = []
    panel_height = 40 + ROW_HEIGHT * len(tools) + 18
    for number, topic in enumerate(topics):
        left = EDGE + (number % 2) * (PANEL_WIDTH + PANEL_GAP)
        panel_parts, text = panel(topic, left, 58 + (number // 2) * panel_height)
        parts += panel_parts
        described.append(text)
    y: float = 58 + math.ceil(len(topics) / 2) * panel_height + 8
    if features:
        matrix, y, text = feature_matrix(features, tools, y - 8)
        parts += matrix
        described.append(text)
    versions = "; ".join(f"{tool} {', '.join(found)}" for tool, found in table.tool_versions.items())
    lines = textwrap.wrap(f"Tool versions: {versions}", FOOTER_LINE_CHARACTERS)
    for line in lines:
        parts.append(f'<text x="{EDGE}" y="{y}" class="quiet footer">{escape(line)}</text>')
        y += 15
    y -= 3
    light, dark = page_colors((*COLORS, *(f"tool-{number}" for number in range(1, len(tools) + 1))))
    style = (
        f":root{{color-scheme:{colors or 'light dark'}}}svg{{{dark if colors == 'dark' else light}width:100%;height:auto;"
        "font:13px Inter,system-ui,sans-serif;font-variant-numeric:tabular-nums}"
        f"{'' if colors else f'@media (prefers-color-scheme:dark){{svg{{{dark}}}}}'}"
        "text{fill:var(--text)}.quiet{fill:var(--quiet)}.title{font-size:16px;font-weight:650}"
        ".topic,.best{font-weight:650}.note{font-weight:400}.second-best{text-decoration:underline}"
        ".tick,.footer{font-size:11px}.tick{text-anchor:middle}.line{stroke:var(--edge)}.axis{stroke:var(--quiet)}"
        ".interval,.range{stroke:var(--text);stroke-width:1.5;fill:none}.range{stroke-dasharray:3 2}"
        ".supported,.partly-supported,.unsupported{stroke-width:2.2;fill:none;stroke-linecap:round;stroke-linejoin:round}"
        ".supported{stroke:var(--supported)}.partly-supported{stroke:var(--partly-supported)}"
        ".unsupported{stroke:var(--unsupported)}.partly{fill:var(--partly-supported);font-weight:650}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {y:.0f}" '
        f'role="img" aria-labelledby="title description">'
        f'<title id="title">{escape(title)}</title>'
        f'<desc id="description">{escape(" ".join([subtitle, *described, f"Tool versions: {versions}."]))}</desc>'
        f"<style>{style}</style>{''.join(parts)}</svg>\n"
    )
