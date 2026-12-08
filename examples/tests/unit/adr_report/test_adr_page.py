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

import inspect
from types import SimpleNamespace
from unittest.mock import Mock

from ansys.saf.glow.solution import NO_ENTITY, MethodStatus
from dash.testing import ignore_register_page

with ignore_register_page():
    from saf.solutions.examples.ui.pages import adr_page


def _undecorated(callback):
    free_variables = callback.__code__.co_freevars
    if "decorated" in free_variables:
        callback = callback.__closure__[free_variables.index("decorated")].cell_contents
    return inspect.unwrap(callback)


def test_generate_report_enables_exports_when_generation_succeeds():
    step = SimpleNamespace(
        report_pdf=object(),
        report_pdf_error="",
        report_pptx=object(),
        report_html_archive=object(),
        report_html_content="<html><body>report</body></html>",
        generate_report=Mock(),
        get_method_state=Mock(return_value=SimpleNamespace(status=MethodStatus.Completed)),
    )
    project = SimpleNamespace(steps=SimpleNamespace(adr_step=step))

    generate_report = _undecorated(adr_page.generate_report)
    report, pdf_disabled, pptx_disabled, html_disabled, notifications = generate_report(1, project)

    step.generate_report.assert_called_once_with()
    assert report.srcDoc.startswith("<html><body>report")
    assert report.srcDoc.endswith("</body></html>")
    assert (pdf_disabled, pptx_disabled, html_disabled) == (False, False, False)
    assert notifications[0]["title"] == "Success"
    assert notifications[0]["color"] == "green"
    assert notifications[0]["message"] == "The report was generated successfully."


def test_generate_report_warns_when_only_pdf_export_is_unavailable():
    step = SimpleNamespace(
        report_pdf=NO_ENTITY,
        report_pdf_error="ADR's browser PDF renderer cannot start its subprocess. Retry without `saf run --debug`.",
        report_pptx=object(),
        report_html_archive=object(),
        report_html_content="<html>report</html>",
        generate_report=Mock(),
        get_method_state=lambda _: SimpleNamespace(status=MethodStatus.Completed),
    )
    project = SimpleNamespace(steps=SimpleNamespace(adr_step=step))

    generate_report = _undecorated(adr_page.generate_report)
    report, pdf_disabled, pptx_disabled, html_disabled, notifications = generate_report(1, project)

    assert report.srcDoc.startswith("<html>report</html>")
    assert (pdf_disabled, pptx_disabled, html_disabled) == (True, False, False)
    notification = notifications[0]
    assert notification["color"] == "orange"
    assert "PDF export is unavailable" in notification["message"]
    assert "Retry without `saf run --debug`" in notification["message"]
