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

from pathlib import Path
from unittest.mock import Mock

from ansys.dynamicreporting.core.serverless import File

from saf.solutions.examples.solution.logic.adr_report.report_definition import (
    HTML_ARCHIVE_FILE_LINK_ITEM_NAME,
    PDF_FILE_UNAVAILABLE_ITEM_NAME,
    PDF_SCENE_UNAVAILABLE_ITEM_NAME,
    PPTX_FILE_UNAVAILABLE_ITEM_NAME,
    PPTX_SCENE_UNAVAILABLE_ITEM_NAME,
)
from saf.solutions.examples.solution.logic.adr_report.report_items import ReportItemFiles, create_report_items


def test_create_report_items_registers_export_messages_and_example_file_link():
    created_items = {}

    def create_item(item_type, *, name, content, tags):
        created_items[name] = {"content": content, "tags": tags}
        item = Mock()
        if item_type is File:
            item.file_path = content
        return item

    adr = Mock()
    adr.create_item.side_effect = create_item
    files = ReportItemFiles(
        image=Path("image.png"),
        scene=Path("scene.scdocx"),
        file=Path("adr_example_file.txt"),
    )

    create_report_items(adr, "project=test", files)

    expected_messages = {
        PDF_SCENE_UNAVAILABLE_ITEM_NAME: "<p>Scene is not available in PDF export.</p>",
        PDF_FILE_UNAVAILABLE_ITEM_NAME: "<p>File download is not available in PDF export.</p>",
        PPTX_SCENE_UNAVAILABLE_ITEM_NAME: "<h6>Scene is not available in PPTX export.</h6>",
        PPTX_FILE_UNAVAILABLE_ITEM_NAME: "<h6>File download is not available in PPTX export.</h6>",
    }
    for item_name, content in expected_messages.items():
        assert created_items[item_name] == {
            "content": content,
            "tags": "adr_reference project=test",
        }

    assert "Download example file" in created_items[HTML_ARCHIVE_FILE_LINK_ITEM_NAME]["content"]
