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

import pytest

from ansys.saf.glow._hps_auth.hps_authentication_type import HpsAuthenticationType
from ansys.saf.testing.solution.const import TestProductInstanceSystemType
from tests.conftest import pytest_configure
from tests.integration.conftest import (
    product_instance_system_factory,
    product_instance_system_uri,
)


def test_parallel_workers_cannot_use_hps_lite():
    config = Mock(spec=pytest.Config)
    config.getoption.side_effect = lambda name, *args, **kwargs: {
        "--hps-lite": "hps-lite.exe",
        "numprocesses": 2,
    }.get(name)
    with pytest.raises(pytest.UsageError, match="--hps-lite requires.*-n 0"):
        pytest_configure(config)


def test_hps_test_fixture_retains_standard_hps_defaults(monkeypatch, tmp_path):
    for name in ("GLOW_HPS_API_KEY", "GLOW_HPS_HOST", "GLOW_HPS_PORT"):
        monkeypatch.delenv(name, raising=False)
    factory = product_instance_system_factory.__wrapped__(  # pyright: ignore[reportAttributeAccessIssue]
        TestProductInstanceSystemType.HPS, tmp_path, "localhost", 12345
    )
    uri = product_instance_system_uri.__wrapped__(factory, None, 12345)  # pyright: ignore[reportAttributeAccessIssue]
    assert uri == "https://localhost:12345/hps"
    assert factory.create_system(uri).auth_type == HpsAuthenticationType.USER_PASSWORD
