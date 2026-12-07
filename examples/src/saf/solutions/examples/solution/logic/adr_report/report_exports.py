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

# ©2026, ANSYS Inc. Unauthorized use, distribution or duplication is prohibited.
"""Rendering and exports of the ADR reference report (HTML, ZIP archive of the HTML report / PowerPoint / PDF)."""

import io
import logging
import os
from pathlib import Path
import sys
import tempfile
import zipfile

from ansys.dynamicreporting.core.serverless import ADR

from saf.solutions.examples.solution.logic.adr_report.report_definition import (
    HTML_ARCHIVE_TEMPLATE_NAME,
    PDF_REPORT_TEMPLATE_NAME,
    PPTX_TEMPLATE_NAME,
    REPORT_TEMPLATE_NAME,
)

logger = logging.getLogger(__name__)

HTML_EXPORT_FILE_NAME = "adr_reference_report.html"


def render_report_html(adr: ADR, item_filter: str) -> str:
    """Render the report as HTML, to be displayed in the application.

    The rendered HTML references the ADR media and static files with the ``/media/`` and
    ``/static_assets/`` URLs, which are served by the routes registered in ``report_routes``.
    """
    return adr.render_report(name=REPORT_TEMPLATE_NAME, item_filter=item_filter)


def export_report_html_archive(adr: ADR, item_filter: str) -> bytes:
    """Export the report as a standalone HTML file with its static assets, packed in a ZIP archive.

    ADR writes the HTML file next to the folders holding its media and static assets (images, CSS,
    JavaScript, fonts), referenced with relative paths. The whole folder is zipped so that the report
    can be opened offline after extracting the archive.

    Returns
    -------
    bytes
        Content of the ZIP archive.
    """
    with tempfile.TemporaryDirectory() as scratch_directory:
        export_directory = Path(scratch_directory)
        adr.export_report_as_html(
            export_directory,
            filename=HTML_EXPORT_FILE_NAME,
            name=HTML_ARCHIVE_TEMPLATE_NAME,
            item_filter=item_filter,
        )
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for file in sorted(export_directory.rglob("*")):
                if file.is_file():
                    archive.write(file, file.relative_to(export_directory))
    return buffer.getvalue()


def export_report_pptx(adr: ADR, item_filter: str) -> bytes:
    """Export the report as a PowerPoint presentation.

    Returns
    -------
    bytes
        Content of the PowerPoint file.
    """
    return adr.render_report_as_pptx(name=PPTX_TEMPLATE_NAME, item_filter=item_filter)


def export_report_pdf(adr: ADR, item_filter: str) -> bytes:
    """Export the report as a PDF document.

    ``ansys-dynamicreporting-core`` renders PDFs with the headless browser shipped with ADR.
    The PDF template uses static HTML equations because the MathML HTML item times out in ADR's
    browser-PDF MathJax readiness wait. A Windows debug-mode subprocess failure receives a
    targeted diagnostic; other failures propagate to the step's generic error handling.

    Returns
    -------
    bytes
        Content of the PDF file.
    """
    try:
        return adr.render_report_as_browser_pdf(
            name=PDF_REPORT_TEMPLATE_NAME,
            item_filter=item_filter,
        )
    except Exception as error:
        if _is_windows_debug_subprocess_error(error):
            raise RuntimeError(
                "ADR's browser PDF renderer cannot start its subprocess with the Windows debug-mode event loop. "
                "Retry without `saf run --debug`."
            ) from error
        raise


def _is_windows_debug_subprocess_error(error: Exception) -> bool:
    """Return whether an exception chain indicates the Windows debug-mode subprocess failure."""
    debug_enabled = os.getenv("GLOW_DEBUG", "").strip().casefold() in {"1", "true", "yes", "on"}
    if sys.platform != "win32" or not debug_enabled:
        return False

    current_error: BaseException | None = error
    while current_error is not None:
        if isinstance(current_error, NotImplementedError) and "subprocess" in str(current_error).casefold():
            return True
        current_error = current_error.__cause__ or current_error.__context__
    return False
