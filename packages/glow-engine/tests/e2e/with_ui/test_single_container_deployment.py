# Copyright (C) 2026 ANSYS, Inc. and/or its affiliates.
# SPDX-License-Identifier: Apache-2.0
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

from collections.abc import Callable
from pathlib import Path
import subprocess

import httpx2
import pytest
from selenium.webdriver.chrome.webdriver import WebDriver
from selenium.webdriver.common.by import By

from ansys.saf.glow.client import Client, Deployment
from ansys.saf.testing.selenium import wait_for_element
from ansys.saf.testing.solution.end_to_end import (
    BaseGlowConfiguration,
    EnvVars,
    GlowBaseProcess,
    GlowDockerProcess,
    GlowSingleContainerProcess,
)
from tests.mocks.solution_end_to_end.solution.definition import EndToEndSolution

pytestmark = [
    pytest.mark.use_ui,
    pytest.mark.parametrize("ui_enabled", [True], indirect=True),
    pytest.mark.parametrize("solution_type", [EndToEndSolution], indirect=True),
    pytest.mark.parametrize(
        "deployment_type", [pytest.param("SingleContainer", marks=pytest.mark.use_containerized)], indirect=True
    ),
]


class SolutionUrlsConfiguration(BaseGlowConfiguration):
    @property
    def env_vars_to_configure(self) -> EnvVars:
        return EnvVars(
            env_vars={
                "GLOW_EXTERNAL_API_URL": "https://api.example.invalid",
                "GLOW_PORTAL_URL": "https://portal.example.invalid",
            },
            only_api=["GLOW_PORTAL_URL"],
            only_ui=["GLOW_EXTERNAL_API_URL"],
        )


def test_single_container_health_check(
    run_glow: Callable[..., GlowBaseProcess[EndToEndSolution]],
    tmp_solutions_dir: dict[type[EndToEndSolution], Path],
):
    process = run_glow(EndToEndSolution, tmp_solutions_dir[EndToEndSolution], ui_enabled=True)
    assert isinstance(process, GlowSingleContainerProcess)
    assert process.healthy
    subprocess.check_call(["docker", "exec", process.api_process, "python", "/glow-test/health.py"])


def test_single_container_solution(
    run_glow: Callable[..., GlowBaseProcess[EndToEndSolution]],
    tmp_solutions_dir: dict[type[EndToEndSolution], Path],
    get_glow_client: Callable[[GlowBaseProcess[EndToEndSolution], str | None], Client[EndToEndSolution]],
    session_selenium_webdriver: WebDriver,
):
    process = run_glow(EndToEndSolution, tmp_solutions_dir[EndToEndSolution], ui_enabled=True, prevent_start=True)
    assert isinstance(process, GlowSingleContainerProcess)
    assert isinstance(process, GlowDockerProcess)
    process.change_configuration(SolutionUrlsConfiguration, restart=False)
    process.start()
    assert process.deployment_type == Deployment.SingleContainer
    assert len(process._containers) == 1
    assert process.healthy
    assert httpx2.get(f"{process.base_api_url}/health").status_code == 200
    response = httpx2.get(f"{process.base_api_url}/")
    assert response.status_code == 200
    assert response.json()["external_api_url"] == "https://api.example.invalid"
    assert process.text_in_output("Running GLOW API server", "api")
    assert not any("Running GLOW API server" in line for line in process.ui_output)
    client = get_glow_client(process, None)
    project = client.create_project("single-container-project")
    assert project.project_id
    assert process.base_ui_url
    assert process.ui_process == process.api_process
    assert httpx2.get(f"{process.base_ui_url}/health").status_code == 200
    assert httpx2.get(f"{process.base_ui_url}/projects/{project.project_id}").status_code == 200
    assert process.text_in_output("Starting gunicorn", "ui")
    assert not any("Starting gunicorn" in line for line in process.api_output)
    session_selenium_webdriver.get(f"{process.base_ui_url}/projects/{project.project_id}")
    portal_link = wait_for_element(
        session_selenium_webdriver, "//a[button[contains(text(), 'Back to Portal')]]", element_type=By.XPATH
    )
    assert portal_link.get_attribute("href") == "https://portal.example.invalid/"
    process.restart(wait_seconds=0)
    assert process.healthy
