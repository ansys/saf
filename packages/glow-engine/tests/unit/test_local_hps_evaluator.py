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

from unittest.mock import Mock

from ansys.hps.client.rms import RmsApi
from ansys.hps.client.rms.models import (
    ApplicationInfo,
    EvaluatorConfiguration,
    EvaluatorConfigurationUpdate,
    EvaluatorRegistration,
)
import pytest

from ansys.saf.glow._hps_auth.hps_authentication_type import HpsAuthenticationType
from ansys.saf.testing.solution.const import TestProductInstanceSystemType
from tests.conftest import pytest_configure
from tests.integration.conftest import (
    product_instance_system_factory,
    product_instance_system_uri,
    register_local_hps_python,
)


class FakeRms(RmsApi):
    def __init__(self, applications: list[ApplicationInfo], evaluators: list[EvaluatorRegistration]):
        self.applications = applications
        self.evaluators = evaluators

    def get_evaluators(self, as_objects=True, **query_params) -> list[EvaluatorRegistration]:
        return self.evaluators

    def get_evaluators_count(self, **query_params) -> int:
        return len(self.evaluators)

    def get_evaluator_configuration(self, id: str, as_object=True) -> EvaluatorConfiguration:  # noqa: A002
        return EvaluatorConfiguration.model_validate({"applications": self.applications})

    def update_evaluator_configuration(
        self,
        id: str,  # noqa: A002
        configuration: EvaluatorConfigurationUpdate,
        as_object=True,
    ) -> EvaluatorConfigurationUpdate:
        assert configuration.applications is not None
        self.applications = configuration.applications
        return configuration


@pytest.mark.parametrize("option", ["--register-local-hps-python", "--hps-lite"])
def test_parallel_workers_cannot_use_local_hps(option: str):
    config = Mock(spec=pytest.Config)
    config.getoption.side_effect = lambda name, *args, **kwargs: {
        option: True,
        "numprocesses": 2,
    }.get(name)
    with pytest.raises(pytest.UsageError, match=f"{option} requires.*-n 0"):
        pytest_configure(config)


def test_hps_test_fixture_retains_standard_hps_defaults(monkeypatch, tmp_path):
    for name in ("GLOW_HPS_API_KEY", "GLOW_HPS_HOST", "GLOW_HPS_PORT"):
        monkeypatch.delenv(name, raising=False)
    factory = product_instance_system_factory.__wrapped__(  # pyright: ignore[reportAttributeAccessIssue]
        TestProductInstanceSystemType.HPS, tmp_path, "localhost"
    )
    uri = product_instance_system_uri.__wrapped__(factory, None, 12345)  # pyright: ignore[reportAttributeAccessIssue]
    assert uri == "https://localhost:12345/hps"
    assert factory.create_system(uri).auth_type == HpsAuthenticationType.USER_PASSWORD


def test_register_local_python_and_preserve_other_changes():
    existing = ApplicationInfo.model_validate(
        {"name": "other", "version": "1", "install_path": "other", "executable": "other"}
    )
    added = ApplicationInfo.model_validate(
        {"name": "another", "version": "1", "install_path": "another", "executable": "another"}
    )
    rms = FakeRms([existing], [EvaluatorRegistration.model_validate({"id": "local", "host_name": "test-host"})])

    with register_local_hps_python(rms, "test-host", "python.exe", "3.12", "tests"):
        assert [app.name for app in rms.applications] == ["other", "Python"]
        rms.applications.append(added)

    assert rms.applications == [existing, added]


def test_register_local_python_rejects_conflicting_version():
    existing = ApplicationInfo.model_validate(
        {"name": "Python", "version": "3.12", "install_path": "other", "executable": "other"}
    )
    rms = FakeRms([existing], [EvaluatorRegistration.model_validate({"id": "local", "host_name": "test-host"})])
    with (
        pytest.raises(RuntimeError, match="already registered"),
        register_local_hps_python(rms, "test-host", "python.exe", "3.12", "tests"),
    ):
        pass
    assert rms.applications == [existing]


@pytest.mark.parametrize("count", [0, 2])
def test_register_local_python_rejects_ambiguous_evaluators(count):
    rms = FakeRms(
        [], [EvaluatorRegistration.model_validate({"id": str(i), "host_name": "test-host"}) for i in range(count)]
    )
    with (
        pytest.raises(RuntimeError, match="exactly one"),
        register_local_hps_python(rms, "test-host", "python.exe", "3.12", "tests"),
    ):
        pass
    assert rms.applications == []


def test_register_local_python_cleans_up_after_error():
    rms = FakeRms([], [EvaluatorRegistration.model_validate({"id": "local", "host_name": "test-host"})])
    with (
        pytest.raises(ValueError, match="test failure"),
        register_local_hps_python(rms, "test-host", "python.exe", "3.12", "tests"),
    ):
        raise ValueError("test failure")
    assert rms.applications == []
