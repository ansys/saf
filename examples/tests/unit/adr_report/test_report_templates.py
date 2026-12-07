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

from unittest.mock import Mock

from saf.solutions.examples.solution.logic.adr_report.report_definition import (
    PDF_FILE_UNAVAILABLE_ITEM_NAME,
    PDF_REPORT_TEMPLATE_NAME,
    PDF_SCENE_UNAVAILABLE_ITEM_NAME,
)
import saf.solutions.examples.solution.logic.adr_report.report_templates as report_templates


def test_pdf_template_routes_scene_and_file_sections_to_unavailable_messages(monkeypatch):
    section_items = {}
    monkeypatch.setattr(report_templates, "_create_table_of_contents_template", Mock())
    monkeypatch.setattr(
        report_templates,
        "create_section_template",
        lambda adr, parent, section, section_number, **kwargs: section_items.update(
            {section.item_type: kwargs["item_name"]}
        ),
    )

    report_templates.create_report_template(
        Mock(),
        template_name=PDF_REPORT_TEMPLATE_NAME,
        scene_item_name=PDF_SCENE_UNAVAILABLE_ITEM_NAME,
        file_item_name=PDF_FILE_UNAVAILABLE_ITEM_NAME,
    )

    assert section_items["scene"] == PDF_SCENE_UNAVAILABLE_ITEM_NAME
    assert section_items["file"] == PDF_FILE_UNAVAILABLE_ITEM_NAME


def test_recreate_report_templates_passes_unavailable_items_to_pdf_template(monkeypatch):
    monkeypatch.setattr(report_templates, "delete_template", Mock())
    create_template = Mock()
    monkeypatch.setattr(report_templates, "create_report_template", create_template)
    monkeypatch.setattr(report_templates, "create_pptx_report_template", Mock())

    report_templates.recreate_report_templates(Mock())

    pdf_call = next(
        template_call
        for template_call in create_template.call_args_list
        if template_call.kwargs.get("template_name") == PDF_REPORT_TEMPLATE_NAME
    )
    assert pdf_call.kwargs["scene_item_name"] == PDF_SCENE_UNAVAILABLE_ITEM_NAME
    assert pdf_call.kwargs["file_item_name"] == PDF_FILE_UNAVAILABLE_ITEM_NAME
