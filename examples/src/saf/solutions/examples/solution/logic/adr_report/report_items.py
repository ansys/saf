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
"""Items of the ADR reference report.

Each function creates the example item of one section of the report and saves it in the ADR database.

Items are created with ``adr.create_item(<ItemType>, name=..., content=..., tags=...)``. The tags are
used to select the items of a given project when rendering the report.
"""

from dataclasses import dataclass
from html import escape
import logging
from pathlib import Path
from textwrap import dedent

from ansys.dynamicreporting.core.serverless import ADR, HTML, File, Image, Item, Scene, String, Table, Tree
import numpy as np
from saf.solutions.examples.solution.logic.adr_report.adr_settings import MEDIA_URL
from saf.solutions.examples.solution.logic.adr_report.report_definition import (
    FILE_SECTION,
    HTML_ARCHIVE_FILE_LINK_ITEM_NAME,
    HTML_SECTION,
    IMAGE_SECTION,
    PDF_HTML_ITEM_NAME,
    PDF_FILE_UNAVAILABLE_ITEM_NAME,
    PDF_SCENE_UNAVAILABLE_ITEM_NAME,
    PPTX_FILE_UNAVAILABLE_ITEM_NAME,
    PPTX_HTML_ITEM_NAME,
    PPTX_SCENE_UNAVAILABLE_ITEM_NAME,
    SCENE_SECTION,
    STRING_SECTION,
    TABLE_SECTION,
    TREE_SECTION,
    build_item_filter,
    build_item_tags,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReportItemFiles:
    """Local files used as content of the file-based report items."""

    image: Path
    scene: Path
    file: Path


def create_string_item(adr: ADR, tags: str) -> Item:
    """Create the example String item."""
    return adr.create_item(
        String,
        name=STRING_SECTION.item_name,
        content= (
            "ADR is a powerful tool. In this example report, you can see how to build a simple report and use"
            " it in your SAF solution. You can also share it with the \"Export\" buttons."
        ),
        tags=tags,
    )


def create_html_item(adr: ADR, tags: str) -> Item:
    """Create the MathML HTML item used by the page and HTML archive reports."""
    content = dedent(
        r"""
        <h3>Example</h3>
        <p>This example is copied from the Beam Bending example. It show how you can use the HTML item to
        write headers, emphasize text, create lists and write equations.</p>

        <h4>Engineering problem</h4>
        <p>Consider a simply supported uniform beam of length <var>l</var> subjected to a concentrated load
        <var>P</var> applied at a specific point. We want to predict the beam deflection given the position
        of <var>P</var> along the beam centerline.</p>

        <h4>Model</h4>
        <p>The Euler-Bernoulli beam theory is used to predict the deflection.</p>

        <p><strong>Assumptions:</strong></p>
        <ul>
            <li><var>H<sub>1</sub></var>: two-dimensional problem.</li>
            <li><var>H<sub>2</sub></var>: the gravity is neglected.</li>
            <li><var>H<sub>3</sub></var>: the beam deflection is very small compared to the length of the beam.</li>
            <li><var>H<sub>3</sub></var>: the beam is made of an homogeneous elastic material.</li>
        </ul>

        <p><strong>Geometry parameters:</strong></p>
        <ul>
            <li><var>l</var>: beam length.</li>
            <li><var>a</var>: distance of the load <var>P</var> with respect to the left support.</li>
            <li><var>b</var>: distance of the load <var>P</var> with respect to the right support.</li>
            <li><var>d</var>: diameter of the beam section.</li>
        </ul>

        <p><strong>Material:</strong></p>
        <ul>
            <li><var>E</var>: Young's modulus of elasticity.</li>
        </ul>

        <p><strong>Loading:</strong></p>
        <ul>
            <li><var>P</var>: concentrated force.</li>
        </ul>

        <h4>Solution</h4>
        <p>Deflection at any section for 0 &lt; <var>x</var> &lt; <var>a</var>:</p>
        <math xmlns="http://www.w3.org/1998/Math/MathML" display="block">
            <mi>y</mi>
            <mo>=</mo>
            <mfrac>
                <mrow><mi>P</mi><mi>b</mi><mi>x</mi></mrow>
                <mrow><mn>6</mn><mi>l</mi><mi>E</mi><mi>I</mi></mrow>
            </mfrac>
            <mrow>
                <mo>(</mo>
                <msup><mi>l</mi><mn>2</mn></msup>
                <mo>-</mo>
                <msup><mi>x</mi><mn>2</mn></msup>
                <mo>-</mo>
                <msup><mi>b</mi><mn>2</mn></msup>
                <mo>)</mo>
            </mrow>
        </math>

        <p>Deflection at any section for <var>a</var> &lt; <var>x</var> &lt; <var>l</var>:</p>
        <math xmlns="http://www.w3.org/1998/Math/MathML" display="block">
            <mi>y</mi>
            <mo>=</mo>
            <mfrac>
                <mrow><mi>P</mi><mi>b</mi></mrow>
                <mrow><mn>6</mn><mi>l</mi><mi>E</mi><mi>I</mi></mrow>
            </mfrac>
            <mrow>
                <mo>(</mo>
                <mfrac><mi>l</mi><mi>b</mi></mfrac>
                <msup>
                    <mrow><mo>(</mo><mi>x</mi><mo>-</mo><mi>a</mi><mo>)</mo></mrow>
                    <mn>3</mn>
                </msup>
                <mo>+</mo>
                <mrow>
                    <mo>(</mo>
                    <msup><mi>l</mi><mn>2</mn></msup>
                    <mo>-</mo>
                    <msup><mi>b</mi><mn>2</mn></msup>
                    <mo>)</mo>
                    <mi>x</mi>
                </mrow>
                <mo>-</mo>
                <msup><mi>x</mi><mn>3</mn></msup>
                <mo>)</mo>
            </mrow>
        </math>
        """
    )
    return adr.create_item(HTML, name=HTML_SECTION.item_name, content=content, tags=tags)


def create_pdf_html_item(adr: ADR, tags: str) -> Item:
    """Create the PDF template's HTML item with static superscript markup instead of MathML."""
    content = dedent(
        """
        <h3>Example</h3>
        <p>This example is copied from the Beam Bending example. It show how you can use the HTML item to
        write headers, emphasize text, create lists and write equations.</p>

        <h4>Engineering problem</h4>
        <p>Consider a simply supported uniform beam of length <var>l</var> subjected to a concentrated load
        <var>P</var> applied at a specific point. We want to predict the beam deflection given the position
        of <var>P</var> along the beam centerline.</p>

        <h4>Model</h4>
        <p>The Euler-Bernoulli beam theory is used to predict the deflection.</p>

        <p><strong>Assumptions:</strong></p>
        <ul>
            <li><var>H<sub>1</sub></var>: two-dimensional problem.</li>
            <li><var>H<sub>2</sub></var>: the gravity is neglected.</li>
            <li><var>H<sub>3</sub></var>: the beam deflection is very small compared to the length of the beam.</li>
            <li><var>H<sub>3</sub></var>: the beam is made of an homogeneous elastic material.</li>
        </ul>

        <p><strong>Geometry parameters:</strong></p>
        <ul>
            <li><var>l</var>: beam length.</li>
            <li><var>a</var>: distance of the load <var>P</var> with respect to the left support.</li>
            <li><var>b</var>: distance of the load <var>P</var> with respect to the right support.</li>
            <li><var>d</var>: diameter of the beam section.</li>
        </ul>

        <p><strong>Material:</strong></p>
        <ul>
            <li><var>E</var>: Young's modulus of elasticity.</li>
        </ul>

        <p><strong>Loading:</strong></p>
        <ul>
            <li><var>P</var>: concentrated force.</li>
        </ul>

        <h4>Solution</h4>
        <p>Deflection at any section for 0 &lt; <var>x</var> &lt; <var>a</var>:</p>
        <p><var>y</var> = (<var>P</var> <var>b</var> <var>x</var> /
        (6 <var>l</var> <var>E</var> <var>I</var>))
        (<var>l</var><sup>2</sup> - <var>x</var><sup>2</sup> - <var>b</var><sup>2</sup>)</p>

        <p>Deflection at any section for <var>a</var> &lt; <var>x</var> &lt; <var>l</var>:</p>
        <p><var>y</var> = (<var>P</var> <var>b</var> /
        (6 <var>l</var> <var>E</var> <var>I</var>))
        ((<var>l</var> / <var>b</var>) (<var>x</var> - <var>a</var>)<sup>3</sup>
        + (<var>l</var><sup>2</sup> - <var>b</var><sup>2</sup>) <var>x</var>
        - <var>x</var><sup>3</sup>)</p>
        """
    )
    return adr.create_item(HTML, name=PDF_HTML_ITEM_NAME, content=content, tags=tags)


def create_pptx_html_item(adr: ADR, tags: str) -> Item:
    """Create compact slide-friendly HTML for ADR's PPTX renderer."""
    content = (
        "<h3>Example</h3>"
        "This example is copied from the Beam Bending example. It show how you can use the HTML item to"
        "write headers, emphasize text, create lists and write equations."
        "<br><br>"
        "<h4>Engineering problem</h4>"
        "Consider a simply supported uniform beam of length l subjected to a concentrated load "
        "P applied at a specific point. We want to predict the beam deflection given the position "
        "of P along the beam centerline."
        "<br><br>"
        "<h4>Model</h4>"
        "The Euler-Bernoulli beam theory is used to predict the deflection."
        "<br><br>"
        "<h6>Assumptions:</h6>"
        "- H1: two-dimensional problem. <br>"
        "- H2: the gravity is neglected. <br>"
        "- H3: the beam deflection is very small compared to the length of the beam. <br>"
        "- H4: the beam is made of an homogeneous elastic material. <br>"
        "<br>"
        "<h6>Geometry parameters:</h6>"
        "- l: beam length. <br>"
        "- a: distance of the load P with respect to the left support. <br>"
        "- b: distance of the load P with respect to the right support. <br>"
        "- d: diameter of the beam section. <br>"
        "<br>"
        "<h6>Material:</h6>"
        "- E: Young's modulus of elasticity. <br>"
        "<br>"
        "<h6>Loading:</h6>"
        "- P: concentrated force. <br>"
        "<br>"
        "<h4>Solution</h4>"
        "Deflection at any section for 0 &lt; x &lt; a:<br>"
        "y = P b x / (6 l E I) (l^2 - x^2 - b^2). "
        "<br><br>"
        "Deflection at any section for a &lt; x &lt; l:<br>"
        "y = (P b / (6 l E I)) ((l / b) (x - a)^3 + (l^2 - b^2) x - x^3). "
    )
    return adr.create_item(HTML, name=PPTX_HTML_ITEM_NAME, content=content, tags=tags)


def create_table_item(adr: ADR, tags: str) -> Item:
    """Create the example Table item."""
    time = np.linspace(0.0, 1.0, 5)
    displacement = 2.0 * time
    stress = 150.0 * time
    table_item = adr.create_item(
        Table,
        name=TABLE_SECTION.item_name,
        content=np.column_stack((time, displacement, stress)),
        tags=tags,
    )
    table_item.labels_row = [f"Step {index + 1}" for index in range(len(time))]
    table_item.labels_column = ["Time [s]", "Displacement [mm]", "Stress [MPa]"]
    table_item.format = "floatdot2"
    table_item.save()
    return table_item


def create_tree_item(adr: ADR, tags: str) -> Item:
    """Create the example Tree item."""
    content = [
        {
            "key": "simulation",
            "name": "Simulation settings",
            "value": "Placeholder values",
            "children": [
                {"key": "solver", "name": "Solver", "value": "Static structural"},
                {
                    "key": "mesh",
                    "name": "Mesh",
                    "value": "",
                    "children": [
                        {"key": "element_size", "name": "Element size [mm]", "value": 5.0},
                        {"key": "element_count", "name": "Element count", "value": 12500},
                    ],
                },
                {"key": "converged", "name": "Converged", "value": True},
            ],
        },
    ]
    return adr.create_item(Tree, name=TREE_SECTION.item_name, content=content, tags=tags)


def create_image_item(adr: ADR, tags: str, image_path: Path) -> Item:
    """Create the example Image item from a PNG, JPG, or TIFF file."""
    return adr.create_item(Image, name=IMAGE_SECTION.item_name, content=str(image_path), tags=tags)


def create_scene_item(adr: ADR, tags: str, scene_path: Path) -> Item:
    """Create the example Scene item from an ADR-supported geometry file."""
    return adr.create_item(Scene, name=SCENE_SECTION.item_name, content=str(scene_path), tags=tags)


def create_file_item(adr: ADR, tags: str, file_path: Path) -> File:
    """Create the example File item from any file."""
    return adr.create_item(File, name=FILE_SECTION.item_name, content=str(file_path), tags=tags)


def create_html_file_download_item(adr: ADR, tags: str, file_item: File, download_file_name: str) -> Item:
    """Create the HTML link used by the standalone archive because ADR omits File items from print exports."""
    if not file_item.file_path:
        raise RuntimeError("ADR did not store the example File item payload.")

    media_file_name = Path(file_item.file_path).name
    media_url = escape(f"{MEDIA_URL}{media_file_name}", quote=True)
    download_name = escape(download_file_name, quote=True)
    content = f'<a href="{media_url}" download="{download_name}">Download example file</a>'
    return adr.create_item(HTML, name=HTML_ARCHIVE_FILE_LINK_ITEM_NAME, content=content, tags=tags)


def create_export_unavailable_item(
    adr: ADR,
    tags: str,
    *,
    item_name: str,
    item_label: str,
    export_format: str,
) -> Item:
    """Create an HTML message for an item unavailable in a specific export format."""
    html_tag = "h6" if export_format == "PPTX" else "p"
    content = f"<{html_tag}>{item_label} is not available in {export_format} export.</{html_tag}>"
    return adr.create_item(HTML, name=item_name, content=content, tags=tags)


def create_report_items(adr: ADR, project_tag: str, files: ReportItemFiles) -> None:
    """Create the example items of every section of the report for a project."""
    tags = build_item_tags(project_tag)
    logger.info("Creating the ADR reference report items (tags: %s).", tags)
    create_string_item(adr, tags)
    create_html_item(adr, tags)
    create_pdf_html_item(adr, tags)
    create_pptx_html_item(adr, tags)
    create_table_item(adr, tags)
    create_tree_item(adr, tags)
    create_image_item(adr, tags, files.image)
    create_scene_item(adr, tags, files.scene)
    file_item = create_file_item(adr, tags, files.file)
    create_html_file_download_item(adr, tags, file_item, files.file.name)
    create_export_unavailable_item(
        adr,
        tags,
        item_name=PDF_SCENE_UNAVAILABLE_ITEM_NAME,
        item_label="Scene",
        export_format="PDF",
    )
    create_export_unavailable_item(
        adr,
        tags,
        item_name=PDF_FILE_UNAVAILABLE_ITEM_NAME,
        item_label="File download",
        export_format="PDF",
    )
    create_export_unavailable_item(
        adr,
        tags,
        item_name=PPTX_SCENE_UNAVAILABLE_ITEM_NAME,
        item_label="Scene",
        export_format="PPTX",
    )
    create_export_unavailable_item(
        adr,
        tags,
        item_name=PPTX_FILE_UNAVAILABLE_ITEM_NAME,
        item_label="File download",
        export_format="PPTX",
    )


def delete_report_items(adr: ADR, project_tag: str) -> None:
    """Delete the report items previously created for a project, together with their media files."""
    items = adr.query(Item, query=build_item_filter(project_tag))
    if items:
        logger.info("Deleting %d existing ADR reference report items (%s).", len(items), project_tag)
        items.delete()
