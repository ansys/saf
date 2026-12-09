# Copyright (C) 2026 ANSYS, Inc. and/or its affiliates.
# SPDX-License-Identifier: Apache-2.0
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Integration tests for the metadata-driven documentation blog."""

from io import StringIO
import os
from pathlib import Path

import pytest
from sphinx.application import Sphinx
from sphinx.errors import ExtensionError

DOC_SOURCE = Path(__file__).resolve().parents[1] / "doc" / "source"


@pytest.fixture
def blog_project(tmp_path: Path) -> Path:
    source = tmp_path / "source"
    (source / "blog").mkdir(parents=True)
    (source / "conf.py").write_text(
        f"import sys\nsys.path.insert(0, {str(DOC_SOURCE / '_ext')!r})\n"
        "extensions = ['saf_blog']\n"
        "project = 'Blog test'\n"
        "html_theme = 'ansys_sphinx_theme'\n"
        f"templates_path = [{str(DOC_SOURCE / '_templates')!r}]\n"
        "html_sidebars = {'index': [], 'blog': ['blog_sidebar.html']}\n",
        encoding="utf-8",
    )
    (source / "index.rst").write_text("Home\n====\n\n.. toctree::\n\n   blog\n", encoding="utf-8")
    (source / "blog.rst").write_text(
        "Blog\n====\n\n.. toctree::\n   :hidden:\n   :glob:\n\n   blog/*\n",
        encoding="utf-8",
    )
    return source


def write_post(source: Path, name: str, title: str, date: str) -> Path:
    post = source / "blog" / f"{name}.rst"
    post.write_text(
        f".. meta::\n   :title: {title}\n   :date: {date}\n"
        "   :description: Tools & workflows\n   :author: SAF Team\n"
        "   :type: Tutorial\n   :tags: Getting started, Workflows\n"
        "   :products: SAF, GLOW\n   :industries: General\n\n"
        f"{title}\n{'#' * len(title)}\n",
        encoding="utf-8",
    )
    return post


def build_app(source: Path) -> Sphinx:
    app = Sphinx(
        srcdir=source,
        confdir=source,
        outdir=source.parent / "html",
        doctreedir=source.parent / "doctrees",
        buildername="html",
        status=StringIO(),
        warning=StringIO(),
        freshenv=True,
    )
    app.build()
    return app


def test_blog_cards_and_incremental_updates(blog_project: Path) -> None:
    older = write_post(blog_project, "a-older", "Older <post>", "2026-12-01")
    newer = write_post(blog_project, "z-newer", "Newer post", "2026-12-10")
    app = build_app(blog_project)
    output = Path(app.outdir)
    html = (output / "blog.html").read_text(encoding="utf-8")
    cards = html.split('id="blog-container"', 1)[1]
    assert cards.index('href="blog/z-newer.html"') < cards.index('href="blog/a-older.html"')
    assert "Older &lt;post&gt;" in html
    first_card = cards.split("</article>", 1)[0]
    author_row, date_row = first_card.split('<p class="saf-blog-meta">', 1)[1].split("<br>", 1)
    assert author_row.index("fa-user") < author_row.index("SAF Team")
    assert date_row.index("fa-calendar") < date_row.index('<time datetime="2026-12-10">') < date_row.index(">Read more")
    assert first_card.index("Tools &amp; workflows") < first_card.index("fa-user")
    assert 'name="type" value="Tutorial"' in html
    assert 'data-type="Tutorial"' in first_card
    assert 'name="tags" value="Getting started"' in html
    assert 'data-tags="Getting started,Workflows"' in first_card
    assert 'name="products"' not in html
    assert 'name="industries"' not in html
    assert 'class="saf-blog-read-more sd-btn sd-btn-outline-primary" href="blog/z-newer.html"' in html
    assert "sd-badge" not in cards
    home = (output / "index.html").read_text(encoding="utf-8")
    assert "sidebar-overview" not in home
    assert "sidebar-overview" not in html
    # The theme hides the primary sidebar unless it contains an ``ast-sidebar-widget``.
    assert 'id="blog-filters" class="ast-sidebar-widget"' in html
    assert app.statuscode == 0

    write_post(blog_project, "z-newer", "Updated post", "2026-12-11")
    timestamp = newer.stat().st_mtime + 2
    os.utime(newer, (timestamp, timestamp))
    app.build()
    html = (output / "blog.html").read_text(encoding="utf-8")
    assert "Updated post" in html
    assert "Newer post" not in html

    older.unlink()
    app.build()
    html = (output / "blog.html").read_text(encoding="utf-8")
    assert "Older &lt;post&gt;" not in html
    assert "Updated post" in html

    write_post(blog_project, "added", "Added post", "2026-12-12")
    app.build()
    html = (output / "blog.html").read_text(encoding="utf-8")
    cards = html.split('id="blog-container"', 1)[1]
    assert cards.index(">Added post</a>") < cards.index(">Updated post</a>")


@pytest.mark.parametrize(
    ("metadata", "message"),
    [
        ("   :date: 2026-12-10\n", "missing blog metadata"),
        ("   :date: tomorrow\n", "blog date must use YYYY-MM-DD"),
        ("   :date: 20261210\n", "blog date must use YYYY-MM-DD"),
        ("   :date: 2026-12-10\n   :image: missing.png\n", "blog image not found"),
    ],
)
def test_invalid_blog_metadata(blog_project: Path, metadata: str, message: str) -> None:
    post = write_post(blog_project, "invalid", "Invalid post", "2026-12-10")
    content = post.read_text(encoding="utf-8")
    if message == "missing blog metadata":
        content = content.replace("   :author: SAF Team\n", "")
    post.write_text(content.replace("   :date: 2026-12-10\n", metadata), encoding="utf-8")
    with pytest.raises(ExtensionError, match=message):
        build_app(blog_project)
