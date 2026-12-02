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

import httpx2
import pytest
from selenium.webdriver.chrome.webdriver import WebDriver
from selenium.webdriver.common.by import By

from ansys.saf.glow.client import InternalSolutionException
from ansys.saf.testing._solution.end_to_end.glow_execution_configurations import EnvVars
from ansys.saf.testing.common import YieldFixture
from ansys.saf.testing.selenium import wait_for_element
from ansys.saf.testing.solution.end_to_end import (
    DeploymentConfiguration,
    GlowBaseProcess,
    HpsParametricSystemEnvVarConfig,
    ProjectFixture,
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
        return EnvVars(env_vars={"GLOW_DEPLOYMENT": "DockerCompose"})


@pytest.fixture(autouse=True)
def legacy_docker_compose_deployment(session_glow: GlowBaseProcess[EndToEndSolution]) -> YieldFixture[None]:
    session_glow.change_configuration(LegacyDockerComposeDeploymentConfiguration, restart=False)
    # Fake HPS host/port (no real HPS needed): just enough for an HPS job to reach the authenticator.
    session_glow.change_configuration(HpsParametricSystemEnvVarConfig)
    yield
    session_glow.configure_default_execution()


def test_dockercompose_solution_runs_as_multicontainer(
    session_glow: GlowBaseProcess[EndToEndSolution],
    function_project: ProjectFixture[EndToEndSolution],
    session_selenium_webdriver: WebDriver,
):
    """The API and UI accept the legacy value and behaves as MultiContainer, not Desktop."""
    # The legacy value is flagged as deprecated in both servers.
    assert session_glow.text_in_output(["GLOW_DEPLOYMENT=DockerCompose is deprecated"], "api")
    assert session_glow.text_in_output(["GLOW_DEPLOYMENT=DockerCompose is deprecated"], "ui")

    # Desktop-only routes are not registered for containerized deployments.
    assert httpx2.post(f"{session_glow.base_api_url}/desktop:exit").status_code == 404

    # Unconfigured, external_api_url falls back to the server's own host/port. Under Desktop that equals base_api_url;
    # in a container it is the internal address, so it differs from the mapped base_api_url.
    response = httpx2.get(f"{session_glow.base_api_url}/")
    assert response.status_code == 200
    assert response.json()["external_api_url"] != session_glow.base_api_url

    # create_hps_authenticator picks OnPremHpsAuthenticator, which fails for lack of token/credentials.
    step = function_project.project.steps.hps_simple_project_step
    with pytest.raises(InternalSolutionException):
        step.start_job_using_ansys_python_and_bdm(ansys_python_version="any")
    # The Desktop authenticator would instead have called the /desktop:hps-auth-info route.
    assert session_glow.text_in_output(["On-prem HPS authentication requires"], "api")

    session_selenium_webdriver.get(function_project.ui_url)
    wait_for_element(session_selenium_webdriver, "page-content")
    # The mock page labels this button from DashClient.get_deployment_type() (Settings().glow_deployment in the UI
    # process); Desktop would show "Back to Projects".
    wait_for_element(session_selenium_webdriver, "//*[contains(text(), 'Back to Portal')]", element_type=By.XPATH)
