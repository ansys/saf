# Copyright (C) 2026 ANSYS, Inc. and/or its affiliates.
# SPDX-License-Identifier: Apache-2.0
#
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Sphinx documentation configuration file."""

from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys

from ansys_sphinx_theme import ansys_favicon, get_version_match  # pyright: ignore[reportMissingTypeStubs]
from sphinx import addnodes
from sphinx.builders.latex import LaTeXBuilder  # pyright: ignore  # pyright: ignore

# Add source to path to import package version
sys.path.insert(0, str(Path(__file__).parent.parent.parent.absolute() / "src"))
from ansys.saf.product_configuration import __version__

THIS_PATH = Path(__file__).parent.resolve()
SAF_CUSTOM_CSS = Path(__file__).resolve().parents[4] / "doc" / "source" / "_static" / "css" / "custom.css"

# ============================================================================
# Project information
# ============================================================================

project = "ansys-saf-product-configuration"
copyright = f"(c) {datetime.now().year} ANSYS, Inc. All rights reserved"  # noqa: A001
author = "ANSYS, Inc."
release = version = __version__
cname = os.getenv("CNAME")
switcher_version = get_version_match(__version__)

# ============================================================================
# General Sphinx configuration
# ============================================================================

source_suffix = ".rst"
master_doc = "index"

# AutoAPI fails to resolve ansys-optislang-core import despite it being present in the environment
suppress_warnings = ["autoapi.python_import_resolution"]

# ============================================================================
# Extensions
# ============================================================================

extensions = [
    "ansys_sphinx_theme.extension.autoapi",
    "numpydoc",
    "sphinx.ext.intersphinx",
    "sphinx_copybutton",
    "sphinx_design",
]

# ============================================================================
# Intersphinx
# ============================================================================

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "sphinx": ("https://www.sphinx-doc.org/en/master", None),
}

# ============================================================================
# LaTeX configuration
# ============================================================================

LaTeXBuilder.supported_image_types = ["image/png", "image/pdf", "image/svg+xml"]

# ============================================================================
# Link check
# ============================================================================

linkcheck_ignore = [
    r"https://sphinxdocs.ansys.com/version/*",
]
if switcher_version != "dev":
    linkcheck_ignore.append(f"https://github.com/ansys/saf-product-configuration/releases/tag/v{__version__}")

# ============================================================================
# HTML output
# ============================================================================

html_favicon = ansys_favicon
html_theme = "ansys_sphinx_theme"
html_short_title = html_title = "SAF Product Configuration for Python"
html_static_path = ["_static"] if (THIS_PATH / "_static").is_dir() else []
html_static_path.append(str(SAF_CUSTOM_CSS))
html_css_files = ["custom.css"]
templates_path = ["_templates"]
html_show_sourcelink = False
html_compact_lists = False

html_context = {
    "github_user": "ansys",
    "github_repo": "saf-product-configuration",
    "github_version": "main",
    "doc_path": "doc/source",
    "default_mode": "dark",
}

html_theme_options = {
    "github_url": "https://github.com/ansys/saf-product-configuration",
    "contact_mail": "solution-applications.maintainers@ansys.com",
    "use_edit_page_button": False,
    "logo": {
        "image_light": "_static/logos/endorsed-ansys-logos-gold-black-rgb.svg",
        "image_dark": "_static/logos/endorsed-ansys-logos-gold-white-rgb.svg",
    },
    "search_filters": {
        "User guide": [
            "user-guide/",
            "getting-started/",
            "index/",
        ],
        "Release notes": ["changelog"],
        "Examples": ["examples/"],
        "Contributing": ["contribute/"],
    },
    "show_breadcrumbs": True,
    "show_prev_next": False,
    "additional_breadcrumbs": [
        ("SAF", f"https://{cname}/version/stable/api/index.html"),
    ],
    "ansys_sphinx_theme_autoapi": {
        "project": project,
        "output": ".",
        "add_toctree_entry": False,
        "options": [
            "members",
            "undoc-members",
            "show-inheritance",
            "show-module-summary",
            "special-members",
            "imported-members",
        ],
    },
    "check_switcher": False,
}


html_theme_options["switcher"] = {
    "json_url": f"https://{cname}/version/stable/api/saf-product-configuration/versions.json",
    "version_match": switcher_version,
}

# ============================================================================
# Jinja configuration
# ============================================================================

jinja_globals = {"version": version}

tox_command = shutil.which("tox")
tox_envs = []
if tox_command:
    tox_envs = subprocess.run(
        [tox_command, "list", "-d", "-q"],
        capture_output=True,
        text=True,
    ).stdout.splitlines()[1:]

jinja_contexts = {
    "toxenvs": {
        "envs": tox_envs,
    },
}

# ============================================================================
# Sphinx event hooks
# ============================================================================


def _rename_api_title(app, docname, source):
    """Replace the default autoapi module title with 'API reference'."""
    if docname == "ansys/saf/product_configuration/index":
        old_title = "The ``ansys.saf.product_configuration`` library"
        old_underline = "=" * len(old_title)
        new_title = "API reference"
        new_underline = "=" * len(new_title)
        source[0] = source[0].replace(f"{old_title}\n{old_underline}", f"{new_title}\n{new_underline}", 1)


HOME_NAV_LABEL = "SAF Product Configuration home"


def _rename_home_navigation(app, doctree, _docname):
    """Replace the theme-generated Home entry with a single labeled root entry."""
    index_page = app.config.root_doc or app.config.master_doc or "index"
    root_toc = app.env.tocs[index_page]
    for toc in root_toc.findall(addnodes.toctree):
        entries = toc.attributes.get("entries", [])
        if not entries:
            continue
        # The theme re-inserts "Home" for every resolved page, so drop all root entries and add one back.
        other_entries = [
            (title, page)
            for title, page in entries
            if not (title in ("Home", HOME_NAV_LABEL) and page in ("self", index_page))
        ]
        toc.attributes["entries"] = [(HOME_NAV_LABEL, "self"), *other_entries]


def _hide_header_navigation_on_landing_page(app, pagename, templatename, context, doctree):
    """Remove all header tabs from the landing page only."""
    index_page = app.config.root_doc or app.config.master_doc or "index"
    if pagename == index_page and "generate_header_nav_html" in context:
        context["generate_header_nav_html"] = lambda *args, **kwargs: ""


def setup(app):
    """Connect Sphinx events."""
    app.connect("source-read", _rename_api_title)
    app.connect("doctree-resolved", _rename_home_navigation, priority=600)
    app.connect("html-page-context", _hide_header_navigation_on_landing_page, priority=600)
