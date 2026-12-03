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

from ansys.saf.glow.client import Client, Deployment
from ansys.saf.testing._solution.end_to_end.glow_execution_configurations import BaseGlowConfiguration, EnvVars
from ansys.saf.testing.solution.end_to_end import GlowBaseProcess, GlowDockerProcess, GlowSingleContainerProcess
from tests.mocks.solution_end_to_end.solution.definition import EndToEndSolution

pytestmark = [
    pytest.mark.parametrize("solution_type", [EndToEndSolution], indirect=True),
    pytest.mark.parametrize("max_number_of_workers", [1], indirect=True),
    pytest.mark.parametrize(
        "deployment_type", [pytest.param("SingleContainer", marks=pytest.mark.use_containerized)], indirect=True
    ),
]


class ScopedEnvironment(BaseGlowConfiguration):
    @property
    def env_vars_to_configure(self) -> EnvVars:
        return EnvVars(
            env_vars={"TEST_SINGLE_API": "api", "TEST_SINGLE_UI": "ui", "GLOW_PORTAL_URL": None},
            only_api=["TEST_SINGLE_API"],
            only_ui=["TEST_SINGLE_UI"],
        )


@pytest.mark.parametrize("use_root_path", [False, True])
@pytest.mark.parametrize("ui_enabled", [False], indirect=True)
def test_container_api_root_path(
    run_glow_production: Callable[..., GlowBaseProcess[EndToEndSolution]],
    tmp_solutions_dir: dict[type[EndToEndSolution], Path],
    use_root_path: bool,
):
    process = run_glow_production(EndToEndSolution, tmp_solutions_dir[EndToEndSolution], use_root_path=use_root_path)
    response = httpx2.get(f"{process.base_api_url}/openapi.json")
    assert response.status_code == 200
    servers = response.json().get("servers", [])
    assert ({"url": "/api"} in servers) == use_root_path


@pytest.mark.parametrize(
    "ui_enabled",
    [False, pytest.param(True, marks=pytest.mark.use_ui)],
    indirect=True,
)
def test_single_container_health_check(
    run_glow: Callable[..., GlowBaseProcess[EndToEndSolution]],
    tmp_solutions_dir: dict[type[EndToEndSolution], Path],
    ui_enabled: bool,
):
    process = run_glow(EndToEndSolution, tmp_solutions_dir[EndToEndSolution], ui_enabled=ui_enabled)
    assert isinstance(process, GlowSingleContainerProcess)
    assert process.healthy
    subprocess.check_call(["docker", "exec", process.api_process, "python", "/glow-test/health.py"])


@pytest.mark.parametrize(
    "ui_enabled",
    [False, pytest.param(True, marks=pytest.mark.use_ui)],
    indirect=True,
)
def test_single_container_solution(
    run_glow: Callable[..., GlowBaseProcess[EndToEndSolution]],
    tmp_solutions_dir: dict[type[EndToEndSolution], Path],
    get_glow_client: Callable[[GlowBaseProcess[EndToEndSolution], str | None], Client[EndToEndSolution]],
    ui_enabled: bool,
):
    process = run_glow(EndToEndSolution, tmp_solutions_dir[EndToEndSolution], ui_enabled=ui_enabled, prevent_start=True)
    assert isinstance(process, GlowSingleContainerProcess)
    assert isinstance(process, GlowDockerProcess)
    process.change_configuration(ScopedEnvironment, restart=False)
    process.start()
    assert process.deployment_type == Deployment.SingleContainer
    assert len(process._containers) == 1
    assert process.healthy
    assert httpx2.get(f"{process.base_api_url}/health").status_code == 200
    assert process.text_in_output("Running GLOW API server", "api")
    assert not any("Running GLOW API server" in line for line in process.ui_output)
    client = get_glow_client(process, None)
    project = client.create_project("single-container-project")
    assert project.project_id
    if ui_enabled:
        assert process.base_ui_url
        assert process.ui_process == process.api_process
        assert httpx2.get(f"{process.base_ui_url}/health").status_code == 200
        assert httpx2.get(f"{process.base_ui_url}/projects/{project.project_id}").status_code == 200
        assert process.text_in_output("Starting gunicorn", "ui")
        assert not any("Starting gunicorn" in line for line in process.api_output)
        code = """
import os
from pathlib import Path
for entry in Path('/proc').iterdir():
    if not entry.name.isdigit():
        continue
    try:
        command = (entry / 'cmdline').read_bytes().split(b'\\0')
        env = (entry / 'environ').read_bytes().split(b'\\0')
    except (OSError, PermissionError):
        continue
    if command[1:3] not in ([b'-m', b'uvicorn'], [b'-m', b'gunicorn']):
        continue
    assert b'TEST_SINGLE_API=api' in env and b'TEST_SINGLE_UI=ui' in env
    assert not any(e.startswith(b'GLOW_PORTAL_URL=') for e in env)
    print(command[2].decode())
"""
        output = subprocess.check_output(["docker", "exec", process.api_process, "python", "-c", code], text=True)
        assert {"uvicorn", "gunicorn"} <= set(output.splitlines())
    else:
        assert process.base_ui_url is None
        assert process.solution_ui_port is None
        assert process.ui_process is None
    process.restart(wait_seconds=0)
    assert process.healthy
