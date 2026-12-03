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

import subprocess
import sys
from pathlib import Path

import pytest
import yaml


@pytest.mark.parametrize(
    "module",
    [
        "_solution.end_to_end.glow_client",
        "_solution.end_to_end.glow_execution_configurations",
        "_solution.end_to_end.glow_process",
        "_solution.end_to_end.glow_server",
        "_solution.end_to_end.project_context",
        "solution.end_to_end",
    ],
)
def test_end_to_end_module_imports_without_glow(module: str) -> None:
    code = """
import builtins
import importlib
import sys

original_import = builtins.__import__
def import_without_glow(name, *args, **kwargs):
    if name == "ansys.saf.glow" or name.startswith("ansys.saf.glow."):
        raise ModuleNotFoundError("GLOW is unavailable", name=name)
    return original_import(name, *args, **kwargs)

builtins.__import__ = import_without_glow
importlib.import_module("ansys.saf.testing." + sys.argv[1])
"""
    result = subprocess.run([sys.executable, "-c", code, module], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_deployment_configuration_with_glow(tmp_path: Path) -> None:
    glow = pytest.importorskip("ansys.saf.glow.client")
    from ansys.saf.testing._solution.end_to_end.glow_execution_configurations import DockerDeploymentConfiguration

    desktop = DockerDeploymentConfiguration(glow.Deployment.Desktop)
    env = {"GLOW_DEPLOYMENT": "original"}
    desktop.setup(env=env)
    assert env["GLOW_DEPLOYMENT"] == "MultiContainer"
    desktop.teardown(env=env)
    assert env["GLOW_DEPLOYMENT"] == "original"

    container = DockerDeploymentConfiguration(glow.Deployment.MultiContainer)
    compose_file = tmp_path / "override.yaml"
    container.setup(compose_override_file=compose_file)
    services = yaml.safe_load(compose_file.read_text())["services"]
    assert services["my-solution-api"]["environment"]["GLOW_DEPLOYMENT"] == "MultiContainer"
    assert services["my-solution-ui"]["environment"]["GLOW_DEPLOYMENT"] == "MultiContainer"
    container.teardown()
    assert not compose_file.exists()


def test_public_configuration_types_support_custom_container_configuration(tmp_path: Path) -> None:
    glow = pytest.importorskip("ansys.saf.glow.client")
    from ansys.saf.testing.solution.end_to_end import BaseGlowConfiguration, EnvVars, Ports, Volumes

    class CustomConfiguration(BaseGlowConfiguration):
        @property
        def env_vars_to_configure(self) -> EnvVars:
            return EnvVars(env_vars={"CUSTOM_SETTING": "value"})

        @property
        def ports_to_expose(self) -> Ports:
            return Ports(api=["1234:1234"])

        @property
        def volumes_to_mount(self) -> Volumes:
            return Volumes(common=["test-data:/data"])

    config = CustomConfiguration(glow.Deployment.SingleContainer)
    compose_file = tmp_path / "override.yaml"
    config.setup(compose_override_file=compose_file)
    service = yaml.safe_load(compose_file.read_text())["services"]["my-solution"]
    assert service["environment"]["CUSTOM_SETTING"] == "value"
    assert service["ports"] == ["1234:1234"]
    assert service["volumes"] == ["test-data:/data"]
