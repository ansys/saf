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
"""Templates of the ADR reference report.

Templates define the layout of the report and select the items to display with filters.
Four report templates are created in the ADR database:

- ``adr-reference-report``: HTML report shown in the page. It contains a table of contents and one section
  template per item type, including the MathML HTML item.
- ``adr-reference-report-html-archive``: HTML archive version that substitutes a portable download link for
  ADR's File item, which is omitted from HTML print exports.
- ``adr-reference-report-pdf``: PDF-specific version using static HTML equations because MathML causes
  ADR's browser-PDF MathJax readiness wait to time out.
- ``adr-reference-pptx-report``: PowerPoint report, built from an input deck whose placeholders
  are filled with the report items.

The templates are shared by all projects. They are recreated at every report generation, so that
they always match this code. Deleting a template also deletes its child templates.
"""

import logging

from ansys.dynamicreporting.core.serverless import ADR, BasicLayout, PanelLayout, PPTXLayout, Template, TOCLayout
from saf.solutions.examples.solution.logic.adr_report.report_definition import (
    HTML_ARCHIVE_FILE_LINK_ITEM_NAME,
    HTML_ARCHIVE_TEMPLATE_NAME,
    PDF_HTML_ITEM_NAME,
    PDF_REPORT_TEMPLATE_NAME,
    PPTX_INPUT_ITEM_NAME,
    PPTX_TEMPLATE_NAME,
    REPORT_SECTIONS,
    REPORT_TEMPLATE_NAME,
    REPORT_TITLE,
    ReportSection,
)

logger = logging.getLogger(__name__)

PPTX_OUTPUT_FILE_NAME = "adr_reference_report.pptx"

# Filter matching no item, for templates that only display their HTML header.
_NO_ITEM_FILTER = "A|i_name|eq|__NonexistentName__;"


def delete_template(adr: ADR, template_name: str) -> None:
    """Delete the templates with the given name, together with their child templates."""
    templates = adr.query(Template, query=f"A|t_name|eq|{template_name};")
    if templates:
        logger.info("Deleting the '%s' ADR template.", template_name)
        templates.delete()


def create_report_template(
    adr: ADR,
    *,
    template_name: str = REPORT_TEMPLATE_NAME,
    section_name_suffix: str = "",
    html_item_name: str | None = None,
    file_item_name: str | None = None,
) -> Template:
    """Create a report template with a title, table of contents, and one section per item type.

    If the creation fails, the partially created template is deleted.
    """
    logger.info("Creating the '%s' ADR template.", template_name)
    report_template = adr.create_template(BasicLayout, name=template_name, parent=None)
    report_template.set_html(
        f"<h1>{REPORT_TITLE}</h1>"
        "<p>This report shows some common item types of Ansys Dynamic Reporting (ADR)."
        " Learn more about how to reproduce this type of reports in the documentation."
        " Each section displays an item type and an example of what you can put in it.</p>"
    )
    report_template.save()

    try:
        _create_table_of_contents_template(
            adr,
            report_template,
            template_name=f"{template_name}-table-of-contents",
        )
        for section_number, section in enumerate(REPORT_SECTIONS, start=1):
            section_item_name = section.item_name
            if section.item_type == "html" and html_item_name is not None:
                section_item_name = html_item_name
            elif section.item_type == "file" and file_item_name is not None:
                section_item_name = file_item_name
            create_section_template(
                adr,
                report_template,
                section,
                section_number,
                name_suffix=section_name_suffix,
                item_name=section_item_name,
            )
    except Exception:
        logger.exception("Failed to create the '%s' ADR template. Deleting it.", template_name)
        report_template.delete()
        raise

    return report_template


def _create_table_of_contents_template(adr: ADR, parent: Template, *, template_name: str) -> Template:
    """Create the table of contents listing the sections flagged as TOC items."""
    toc_template = adr.create_template(TOCLayout, name=template_name, parent=parent)
    toc_template.set_html("<h2>Table of contents</h2>")
    toc_template.add_params({"TOCitems": 1})
    toc_template.set_filter(_NO_ITEM_FILTER)
    toc_template.save()
    return toc_template


def create_section_template(
    adr: ADR,
    parent: Template,
    section: ReportSection,
    section_number: int,
    *,
    name_suffix: str = "",
    item_name: str | None = None,
) -> Template:
    """Create the template of one section: a title, the explanation of the item type, and the example item."""
    section_template = adr.create_template(
        PanelLayout,
        name=f"{section.template_name}{name_suffix}",
        parent=parent,
    )
    section_template.set_html(f"<h2>{section_number}. {section.title}</h2><p>{section.description}</p>")
    section_template.add_property({"TOCItem": "1"})
    selected_item_name = section.item_name if item_name is None else item_name
    section_template.set_filter(f"A|i_name|eq|{selected_item_name};")
    section_template.save()
    return section_template


def create_pptx_report_template(adr: ADR) -> Template:
    """Create the PowerPoint report template.

    The template fills the placeholders of the input deck stored in the ``PPTX_INPUT_ITEM_NAME``
    File item, using every slide of the deck.
    """
    logger.info("Creating the '%s' ADR template.", PPTX_TEMPLATE_NAME)
    pptx_template = adr.create_template(PPTXLayout, name=PPTX_TEMPLATE_NAME, parent=None)
    pptx_template.input_pptx = PPTX_INPUT_ITEM_NAME
    pptx_template.output_pptx = PPTX_OUTPUT_FILE_NAME
    pptx_template.use_all_slides = "1"
    pptx_template.html_font_scale = "0.85"
    pptx_template.save()
    return pptx_template


def recreate_report_templates(adr: ADR) -> None:
    """Replace the page, HTML archive, PDF, and PowerPoint report templates."""
    delete_template(adr, REPORT_TEMPLATE_NAME)
    delete_template(adr, HTML_ARCHIVE_TEMPLATE_NAME)
    delete_template(adr, PDF_REPORT_TEMPLATE_NAME)
    create_report_template(adr)
    create_report_template(
        adr,
        template_name=HTML_ARCHIVE_TEMPLATE_NAME,
        section_name_suffix=" (HTML archive)",
        file_item_name=HTML_ARCHIVE_FILE_LINK_ITEM_NAME,
    )
    create_report_template(
        adr,
        template_name=PDF_REPORT_TEMPLATE_NAME,
        section_name_suffix=" (PDF)",
        html_item_name=PDF_HTML_ITEM_NAME,
    )
    delete_template(adr, PPTX_TEMPLATE_NAME)
    create_pptx_report_template(adr)
