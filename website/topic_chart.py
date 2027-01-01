# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import math
import re
from collections.abc import Sequence
from html import escape

from website.render_pages import PAGE_FILES
from website.topic_aggregates import TopicTable

WIDTH = 480
EDGE = 16
AXIS_START = 140
AXIS_END = 412
ROW_HEIGHT = 18
BAR_HEIGHT = 10
COLORS = ("text", "quiet", "edge")


def page_colors(names: Sequence[str]) -> tuple[str, str]:
    """The light and the dark values of colors of the website, as CSS declarations. The chart has no other colors."""
    style = (PAGE_FILES / "style.css").read_text()
    found = {name: values for name, *values in re.findall(r"--([\w-]+): light-dark\((#\w+), (#\w+)\);", style)}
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


def topic_chart_svg(heading: str, table: TopicTable, tools: Sequence[str]) -> str | None:
    """The chart of one summary by topic: per topic one bar per tool on a logarithmic axis.

    The bars start at 1, the number of the baseline tool or of the best tool. None if no topic has a number.
    tools has every tool of the benchmark type in the order of the pages, which gives each tool its color.
    """
    topics = [topic for topic in table.topics if topic.has_numbers]
    if not topics:
        return None
    lowest, highest = axis_doublings(
        [cell.ratio for topic in topics for cell in topic.cells.values() if cell.ratio is not None]
    )

    def position(doublings: float) -> float:
        return AXIS_START + (AXIS_END - AXIS_START) * (doublings - lowest) / (highest - lowest)

    lines = {doublings: position(doublings) for doublings in range(lowest, highest + 1)}
    reference = table.baseline_tool or "the best tool"
    title = f"{heading}: times worse than {reference}"
    better = "Left of 1× is better. " if lowest < 0 else "Shorter is better. "
    parts = [
        f'<text x="{EDGE}" y="28" class="title">{escape(title)}</text>',
        f'<text x="{EDGE}" y="47" class="quiet">Summary by topic. {better}Each line doubles the number.</text>',
        *(
            f'<text x="{x:.1f}" y="72" class="quiet tick">{tick_text(doublings)}</text>'
            for doublings, x in lines.items()
        ),
    ]
    described = []
    y = 80.0
    for topic in topics:
        rows_top = y + 24
        rows_bottom = rows_top + ROW_HEIGHT * len(tools)
        note = " (vs. the best tool)" if table.baseline_tool and topic.compared_with_best_tool else ""
        parts.append(
            f'<text x="{EDGE}" y="{y + 16}" class="topic">{escape(topic.name)}<tspan class="quiet note">{note}</tspan></text>'
        )
        parts += [
            f'<path d="M{x:.1f} {rows_top - 3}V{rows_bottom + 3}" class="{"axis" if doublings == 0 else "line"}"/>'
            for doublings, x in lines.items()
        ]
        values = []
        for number, tool in enumerate(tools, start=1):
            cell = topic.cells[tool]
            top = rows_top + ROW_HEIGHT * (number - 1)
            text_y = top + 13
            parts.append(f'<text x="{EDGE}" y="{text_y}" class="quiet">{escape(tool)}</text>')
            if cell.ratio is None:
                parts.append(f'<text x="{lines[0] + 6:.1f}" y="{text_y}" class="quiet">{escape(cell.text)}</text>')
            else:
                end = position(math.log2(cell.ratio))
                # A tool with 1 has no length. It keeps a short mark on the line, so it differs from a tool without number.
                start, end = (lines[0] - 1.5, lines[0] + 1.5) if abs(end - lines[0]) < 3 else (lines[0], end)
                mark = f' class="{cell.mark}"' if cell.mark else ""
                parts.append(f'<path d="{bar_path(start, end, top + 4)}" fill="var(--tool-{number})"/>')
                parts.append(f'<text x="{max(start, end) + 6:.1f}" y="{text_y}"{mark}>{escape(cell.text)}</text>')
            values.append(f"{tool} {cell.text}")
        described.append(f"{topic.name}{note}: {', '.join(values)}.")
        y = rows_bottom + 14
    light, dark = page_colors((*COLORS, *(f"tool-{number}" for number in range(1, len(tools) + 1))))
    style = (
        f":root{{color-scheme:light dark}}svg{{{light}width:100%;max-width:{WIDTH}px;height:auto;"
        "font:13px Inter,system-ui,sans-serif;font-variant-numeric:tabular-nums}"
        f"@media (prefers-color-scheme:dark){{svg{{{dark}}}}}"
        "text{fill:var(--text)}.quiet{fill:var(--quiet)}.title{font-size:16px;font-weight:650}"
        ".topic,.best{font-weight:650}.note{font-weight:400}.second-best{text-decoration:underline}"
        ".tick{font-size:11px;text-anchor:middle}.line{stroke:var(--edge)}.axis{stroke:var(--quiet)}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {y:.0f}" '
        f'role="img" aria-labelledby="title description">'
        f'<title id="title">{escape(title)}</title><desc id="description">{escape(" ".join(described))}</desc>'
        f"<style>{style}</style>{''.join(parts)}</svg>\n"
    )
