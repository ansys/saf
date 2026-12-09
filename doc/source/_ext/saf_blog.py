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

"""Render the blog listing from the metadata of its Sphinx documents."""

from datetime import date
from pathlib import Path

from docutils import nodes
from sphinx.errors import ExtensionError

FILTERS = {"type": "Type", "tags": "Tags"}


def collect_blog_metadata(app, doctree):
    """Use Sphinx's metadata store, which handles parallel merges and document purges."""
    docname = app.env.docname
    if docname.startswith("blog/"):
        app.env.metadata[docname]["saf_blog"] = {
            node["name"]: node["content"] for node in doctree.findall(nodes.meta) if "name" in node
        }


def refresh_blog(app, env, added, changed, removed):
    """Refresh the listing even when only a post has changed or been removed."""
    return ["blog"] if "blog" in env.found_docs else []


def render_blog(app, pagename, templatename, context, doctree):
    """Collect post metadata after all documents have been read, including in parallel."""
    if pagename != "blog":
        return None

    posts = []
    for docname in sorted(app.env.found_docs):
        if not docname.startswith("blog/"):
            continue
        metadata = app.env.metadata[docname].get("saf_blog", {})
        missing = [key for key in ("title", "description", "author", "date") if not metadata.get(key)]
        if missing:
            raise ExtensionError(f"{docname}: missing blog metadata: {', '.join(missing)}")
        try:
            parsed_date = date.fromisoformat(metadata["date"])
        except ValueError as error:
            raise ExtensionError(f"{docname}: blog date must use YYYY-MM-DD") from error
        if parsed_date.isoformat() != metadata["date"]:
            raise ExtensionError(f"{docname}: blog date must use YYYY-MM-DD")
        image = metadata.get("image")
        if image and not (Path(app.srcdir) / "_static" / image).is_file():
            raise ExtensionError(f"{docname}: blog image not found: _static/{image}")
        post = {**metadata, "docname": docname}
        for field in FILTERS:
            post[field] = sorted({value.strip() for value in metadata.get(field, "").split(",") if value.strip()})
        posts.append(post)

    context["blog_posts"] = sorted(posts, key=lambda post: post["date"], reverse=True)
    context["blog_filters"] = {
        field: {"title": title, "values": sorted({value for post in posts for value in post[field]})}
        for field, title in FILTERS.items()
    }
    return "blog.html"


def setup(app):
    app.connect("doctree-read", collect_blog_metadata)
    app.connect("env-get-outdated", refresh_blog)
    app.connect("html-page-context", render_blog)
    return {"env_version": 1, "parallel_read_safe": True, "parallel_write_safe": True}
