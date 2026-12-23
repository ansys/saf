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
from pathlib import Path
import subprocess

import httpx2
import pytest
from pytest_mock import MockerFixture
from tenacity import Future, RetryError, TryAgain

from ansys.saf.testing._hps.process import hps_deployment_process
from ansys.saf.testing._hps.process.hps_deployment_process import HpsDeploymentProcess


def test_wait_for_rms_api_until_available(mocker: MockerFixture) -> None:
    request = httpx2.Request("GET", "https://localhost:8443/hps/rms/api/v1")
    get = mocker.patch.object(
        httpx2,
        "get",
        side_effect=[
            httpx2.Response(404, request=request),
            httpx2.Response(200, request=request),
        ],
    )

    HpsDeploymentProcess._wait_for_rms_ready("localhost")

    assert get.call_count == 2
    assert get.call_args_list[0].args == ("https://localhost:8443/hps/rms/api/v1",)


class Deployment(Enum):
    DockerCompose = "DockerCompose"


@pytest.fixture
def diagnostics(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture):
    monkeypatch.chdir(tmp_path)
    mocker.patch.object(hps_deployment_process, "configuring_hps_deployment")
    mocker.patch.object(hps_deployment_process, "get_hps_external_name", return_value="localhost")
    return mocker.patch.object(
        subprocess,
        "run",
        side_effect=[
            subprocess.CompletedProcess([], 0, stdout="jms exited\n"),
            subprocess.CompletedProcess([], 0, stdout="jms: database unavailable\n"),
        ],
    )


@pytest.mark.parametrize("readiness_failure", [False, True])
def test_startup_failure_collects_diagnostics_and_preserves_error(
    readiness_failure: bool, diagnostics, mocker: MockerFixture, caplog: pytest.LogCaptureFixture
) -> None:
    future = Future(1)
    future.set_exception(TryAgain())
    error = (
        RetryError(future) if readiness_failure else subprocess.CalledProcessError(1, ["docker"], output="up failed")
    )
    mocker.patch.object(subprocess, "check_output", side_effect=None if readiness_failure else error)
    mocker.patch.object(HpsDeploymentProcess, "_wait_for_healthy", side_effect=error)

    with pytest.raises(type(error)) as raised:
        HpsDeploymentProcess.run(Deployment.DockerCompose)

    assert raised.value is error
    assert "jms exited" in caplog.text
    assert "database unavailable" in caplog.text
    content = Path("hps_deployment_logs.txt").read_text(encoding="utf-8")
    assert "jms exited" in content
    assert "database unavailable" in content
    assert diagnostics.call_args_list[0].args[0][-2:] == ["ps", "--all"]


@pytest.mark.parametrize("failure", ["exit-code", "timeout"])
def test_diagnostic_failure_does_not_prevent_teardown(
    failure: str, diagnostics, mocker: MockerFixture, caplog: pytest.LogCaptureFixture
) -> None:
    diagnostics.side_effect = [
        subprocess.CompletedProcess([], 1, stdout="daemon unavailable\n")
        if failure == "exit-code"
        else subprocess.TimeoutExpired(["docker"], 30),
        subprocess.CompletedProcess([], 0, stdout="jms stopped\n"),
    ]
    down = mocker.patch.object(subprocess, "check_output", return_value="")
    Path("hps_deployment_logs.txt").write_text("previous startup diagnostics\n", encoding="utf-8")

    HpsDeploymentProcess.stop()

    assert down.call_args.args[0][-2:] == ["down", "-v"]
    content = Path("hps_deployment_logs.txt").read_text(encoding="utf-8")
    assert "previous startup diagnostics" in content
    assert "jms stopped" in content
    assert "failed" in caplog.text or "Could not collect" in caplog.text


def test_unwritable_diagnostics_file_does_not_prevent_teardown(
    diagnostics, mocker: MockerFixture, caplog: pytest.LogCaptureFixture
) -> None:
    Path("hps_deployment_logs.txt").mkdir()
    down = mocker.patch.object(subprocess, "check_output", return_value="")

    HpsDeploymentProcess.stop()

    down.assert_called_once()
    diagnostics.assert_not_called()
    assert "Could not open HPS deployment diagnostics file" in caplog.text
