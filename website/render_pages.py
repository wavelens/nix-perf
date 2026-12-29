# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import os
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from agent.result_folders import PUBLISHED_SOURCES

TEMPLATES = Path(__file__).parent / "templates"
PAGE_FILES = Path(__file__).parent / "page_files"


def render_page(template: str, site_root: str | None, **values: object) -> str:
    environment = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    return environment.get_template(template).render(
        site_root=site_root,
        page_files=f"{site_root or ''}page_files",
        published_sources=sorted(str(source) for source in PUBLISHED_SOURCES),
        **values,
    )


def copy_page_assets(folder: Path) -> None:
    target = folder / "page_files"
    target.mkdir(parents=True, exist_ok=True)
    font_and_graph_library = Path(os.environ["NIX_PERF_WEBSITE_FILES"])
    for source in (*PAGE_FILES.iterdir(), *font_and_graph_library.iterdir()):
        (target / source.name).write_bytes(source.read_bytes())
