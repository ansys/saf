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

import logging
from unittest.mock import Mock
from uuid import uuid4

from ansys.saf.glow.solution import NO_ENTITY, EntityHandle

import saf.solutions.examples.solution.steps.adr_step as adr_step_module
from saf.solutions.examples.solution.steps.adr_step import AdrStep


def test_pdf_export_failure_does_not_raise_or_keep_a_stale_pdf(monkeypatch, caplog):
    step = AdrStep()
    step.report_pdf = EntityHandle(is_blob=True, entity_id=uuid4(), opaque_identifier="old-report.pdf")
    pdf_export = Mock(side_effect=RuntimeError("browser subprocess unavailable"))
    monkeypatch.setattr(adr_step_module, "export_report_pdf", pdf_export)

    with caplog.at_level(logging.WARNING, logger=adr_step_module.logger.name):
        step._export_pdf(Mock(), "item-filter")

    assert step.report_pdf == NO_ENTITY
    assert step.report_pdf_error == "browser subprocess unavailable"
    assert pdf_export.call_count == 1
    assert "report remains available in the other formats" in caplog.text
    assert "browser subprocess unavailable" in caplog.text
