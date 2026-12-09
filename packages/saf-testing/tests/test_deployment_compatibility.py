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

from enum import Enum
from subprocess import CompletedProcess

import pytest

from ansys.saf.testing._hps.process.hps_scaler_process import HpsScalerProcess
from ansys.saf.testing._hps.scripts.hps_installer import get_hps_external_name
from ansys.saf.testing._solution.deployment import deployment_from_name, is_containerized_deployment


class LegacyDeployment(Enum):
    Desktop = "Desktop"
    DockerCompose = "DockerCompose"


class CurrentDeployment(Enum):
    Desktop = "Desktop"
    SingleContainer = "SingleContainer"
    MultiContainer = "MultiContainer"
    DockerCompose = MultiContainer
    Other = "Other"


def test_multicontainer_name_resolves_to_legacy_docker_compose() -> None:
    assert deployment_from_name("MultiContainer", LegacyDeployment) is LegacyDeployment.DockerCompose


def test_legacy_and_current_container_deployments_are_equivalent() -> None:
    assert is_containerized_deployment(LegacyDeployment.DockerCompose)
    assert is_containerized_deployment(CurrentDeployment.SingleContainer)
    assert is_containerized_deployment(CurrentDeployment.MultiContainer)


def test_unknown_deployment_name_is_not_normalized() -> None:
    with pytest.raises(KeyError) as error:
        deployment_from_name("Unknown", LegacyDeployment)
    assert error.value.args == ("Unknown",)


@pytest.mark.parametrize(
    ("deployment", "expected"),
    [
        (CurrentDeployment.Desktop, "localhost"),
        (CurrentDeployment.SingleContainer, "192.0.2.1"),
        (CurrentDeployment.MultiContainer, "192.0.2.1"),
        (LegacyDeployment.DockerCompose, "192.0.2.1"),
    ],
)
def test_hps_external_name_uses_container_host_address(
    deployment: Enum, expected: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ansys.saf.testing._hps.scripts.hps_installer.platform.system", lambda: "Linux")
    monkeypatch.setattr(
        "ansys.saf.testing._hps.scripts.hps_installer.subprocess.run",
        lambda *args, **kwargs: CompletedProcess(args=[], returncode=0, stdout="    inet 192.0.2.1/24\n"),
    )
    assert get_hps_external_name(deployment) == expected


@pytest.mark.parametrize(
    ("deployment", "system", "expected"),
    [
        (CurrentDeployment.Desktop, "Linux", "localhost"),
        (CurrentDeployment.Other, "Linux", "localhost"),
        (CurrentDeployment.SingleContainer, "Linux", "host.docker.internal"),
        (CurrentDeployment.MultiContainer, "Linux", "host.docker.internal"),
        (CurrentDeployment.SingleContainer, "Windows", "localhost"),
    ],
)
def test_hps_scaler_default_product_host(
    deployment: Enum, system: str, expected: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ansys.saf.testing._hps.process.hps_scaler_process.platform.system", lambda: system)
    monkeypatch.setattr(
        "ansys.saf.testing._hps.process.hps_scaler_process.get_hps_external_name", lambda _: "localhost"
    )
    assert HpsScalerProcess(deployment).product_host == expected
