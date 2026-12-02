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

"""Retro-compatibility: GLOW_DEPLOYMENT=DockerCompose is internally turned into MultiContainer."""

from collections.abc import Callable
from pathlib import Path

import httpx2
import pytest
from selenium.webdriver.chrome.webdriver import WebDriver
from selenium.webdriver.common.by import By

from ansys.saf.glow.client import Client
from ansys.saf.testing._solution.end_to_end.glow_execution_configurations import EnvVars
from ansys.saf.testing.selenium import wait_for_element
from ansys.saf.testing.solution.end_to_end import (
    DeploymentConfiguration,
    GlowBaseProcess,
)
from tests.mocks.solution_end_to_end.solution.definition import EndToEndSolution

pytestmark = [
    pytest.mark.parametrize("solution_type", [EndToEndSolution], indirect=True),
    pytest.mark.use_ui,
    pytest.mark.parametrize("ui_enabled", [True], indirect=True),
    pytest.mark.parametrize(
        "deployment_type",
        [pytest.param("MultiContainer", marks=pytest.mark.use_containerized)],
        indirect=True,
    ),
]


class LegacyDockerComposeDeploymentConfiguration(DeploymentConfiguration):
    @property
    def env_vars_to_configure(self) -> EnvVars:
        # Applied to both the api and ui containers.
        return EnvVars(
            env_vars={
                "GLOW_DEPLOYMENT": "DockerCompose",
                "PYTHONWARNINGS": "default:GLOW_DEPLOYMENT=DockerCompose is deprecated:DeprecationWarning",
            },
        )


def test_dockercompose_solution_runs_as_multicontainer(
    run_glow: Callable[..., GlowBaseProcess[EndToEndSolution]],
    tmp_solutions_dir: dict[type[EndToEndSolution], Path],
    get_glow_client: Callable[[GlowBaseProcess[EndToEndSolution], str | None], Client[EndToEndSolution]],
    session_selenium_webdriver: WebDriver,
):
    """The API and UI accept the legacy value and behaves as MultiContainer, not Desktop."""
    glow_proc = run_glow(EndToEndSolution, tmp_solutions_dir[EndToEndSolution], prevent_start=True)
    _ = glow_proc.change_configuration(LegacyDockerComposeDeploymentConfiguration)
    assert glow_proc.healthy

    # The legacy value is flagged as deprecated in both servers.
    assert glow_proc.text_in_output(["GLOW_DEPLOYMENT=DockerCompose is deprecated. Use MultiContainer instead."], "api")
    assert glow_proc.text_in_output(["GLOW_DEPLOYMENT=DockerCompose is deprecated. Use MultiContainer instead."], "ui")

    # Desktop-only routes are not registered for containerized deployments.
    assert httpx2.post(f"{glow_proc.base_api_url}/desktop:exit").status_code == 404

    # Unconfigured, external_api_url falls back to the server's own host/port. Under Desktop that equals base_api_url;
    # in a container it is the internal address, so it differs from the mapped base_api_url.
    response = httpx2.get(f"{glow_proc.base_api_url}/")
    assert response.status_code == 200
    assert response.json()["external_api_url"] != glow_proc.base_api_url

    # The project page should be accessible and display the correct deployment type.
    assert glow_proc.base_ui_url

    client = get_glow_client(glow_proc, None)
    project = client.create_project("my-test-project")
    session_selenium_webdriver.get(glow_proc.base_ui_url + f"/projects/{project.project_id}")
    wait_for_element(session_selenium_webdriver, "page-content")
    # The mock page labels this button from DashClient.get_deployment_type() (Settings().glow_deployment in the UI
    # process); Desktop would show "Back to Projects".
    wait_for_element(session_selenium_webdriver, "//*[contains(text(), 'Back to Portal')]", element_type=By.XPATH)
