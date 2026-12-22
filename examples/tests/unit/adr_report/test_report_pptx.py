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

from pptx import Presentation
import pytest

from saf.solutions.examples.solution.logic.adr_report.report_definition import (
    FILE_SECTION,
    HTML_SECTION,
    PPTX_FILE_UNAVAILABLE_ITEM_NAME,
    PPTX_HTML_ITEM_NAME,
    PPTX_SCENE_UNAVAILABLE_ITEM_NAME,
    SCENE_SECTION,
)
from saf.solutions.examples.solution.logic.adr_report.report_pptx import build_pptx_input_deck


def test_pptx_html_placeholder_requests_25_fragments_per_slide(tmp_path):
    deck_path = build_pptx_input_deck(tmp_path / "input.pptx")
    presentation = Presentation(str(deck_path))
    html_slide = next(slide for slide in presentation.slides if slide.shapes.title.text == HTML_SECTION.title)

    assert html_slide.placeholders[1].name == f"Nexus:query=A|i_name|eq|{PPTX_HTML_ITEM_NAME};&lines=31"


@pytest.mark.parametrize(
    ("section", "item_name"),
    [
        (SCENE_SECTION, PPTX_SCENE_UNAVAILABLE_ITEM_NAME),
        (FILE_SECTION, PPTX_FILE_UNAVAILABLE_ITEM_NAME),
    ],
)
def test_pptx_scene_and_file_sections_use_text_placeholders(tmp_path, section, item_name):
    deck_path = build_pptx_input_deck(tmp_path / "input.pptx")
    presentation = Presentation(str(deck_path))
    slide = next(slide for slide in presentation.slides if slide.shapes.title.text == section.title)
    placeholder = slide.placeholders[1]

    assert placeholder.name == f"Nexus:query=A|i_name|eq|{item_name};"
    assert placeholder.element.ph.get("type") == "body"
