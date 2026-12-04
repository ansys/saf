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

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from saf.solutions.examples.solution.logic.adr_report import report_exports


def test_export_report_pdf_identifies_windows_debug_subprocess_failure(monkeypatch):
    monkeypatch.setattr(report_exports, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("GLOW_DEBUG", "true")

    def render_pdf(**kwargs):
        try:
            raise NotImplementedError("subprocesses are not supported")
        except NotImplementedError as cause:
            raise RuntimeError("Browser PDF rendering failed") from cause

    adr = Mock()
    adr.render_report_as_browser_pdf.side_effect = render_pdf

    with pytest.raises(RuntimeError, match="Windows debug-mode event loop") as error:
        report_exports.export_report_pdf(adr, "item-filter")

    assert isinstance(error.value.__cause__, RuntimeError)


def test_export_report_pdf_preserves_other_errors(monkeypatch):
    monkeypatch.setattr(report_exports, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("GLOW_DEBUG", "true")
    error = RuntimeError("browser executable not found")
    adr = Mock()
    adr.render_report_as_browser_pdf.side_effect = error

    with pytest.raises(RuntimeError, match="browser executable not found") as error_info:
        report_exports.export_report_pdf(adr, "item-filter")

    assert error_info.value is error


@pytest.mark.parametrize(
    ("platform", "debug_enabled"),
    [("win32", "false"), ("linux", "true")],
)
def test_export_report_pdf_only_special_cases_windows_debug(monkeypatch, platform, debug_enabled):
    monkeypatch.setattr(report_exports, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setenv("GLOW_DEBUG", debug_enabled)

    def render_pdf(**kwargs):
        try:
            raise NotImplementedError("subprocesses are not supported")
        except NotImplementedError as cause:
            raise RuntimeError("Browser PDF rendering failed") from cause

    adr = Mock()
    adr.render_report_as_browser_pdf.side_effect = render_pdf

    with pytest.raises(RuntimeError, match="Browser PDF rendering failed") as error:
        report_exports.export_report_pdf(adr, "item-filter")

    assert isinstance(error.value.__cause__, NotImplementedError)
