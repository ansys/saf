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
import time
from types import SimpleNamespace

import httpx2
import pytest

from ansys.saf.testing._solution.end_to_end import glow_process
from ansys.saf.testing._solution.end_to_end._typing import SolutionProtocol


@pytest.fixture
def health_responses(monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[str]]:
    """Replace the health endpoint with the given status codes (or exceptions), repeating the last one."""
    monkeypatch.setattr(glow_process, "DEFAULT_CONFIGURATIONS", [])
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)
    requested_urls: list[str] = []

    def configure(*responses: int | Exception) -> list[str]:
        remaining = list(responses)

        def get(url: str, **_kwargs: object):
            if len(requested_urls) > 1000:
                pytest.fail("Health check did not stop retrying")
            requested_urls.append(url)
            response = remaining.pop(0) if len(remaining) > 1 else remaining[0]
            if isinstance(response, Exception):
                raise response
            return SimpleNamespace(status_code=response)

        monkeypatch.setattr(httpx2, "get", get)
        return requested_urls

    return configure


def test_multicontainer_health_is_checked_on_every_read(tmp_path: Path, health_responses: Callable[..., list[str]]):
    process = glow_process.GlowDockerProcess(tmp_path / "docker-compose.yaml", SolutionProtocol, api_host_port=48101)
    health_responses(200, httpx2.ConnectError("container stopped"))

    assert process.healthy
    assert not process.healthy


def test_multicontainer_health_gives_up_on_non_200(tmp_path: Path, health_responses: Callable[..., list[str]]):
    process = glow_process.GlowDockerProcess(tmp_path / "docker-compose.yaml", SolutionProtocol, api_host_port=48101)
    health_responses(503)

    assert not process.healthy


def test_single_container_health_checks_api_and_ui(tmp_path: Path, health_responses: Callable[..., list[str]]):
    process = glow_process.GlowSingleContainerProcess(
        tmp_path / "docker-compose.yaml", SolutionProtocol, ui_enabled=True, api_host_port=48101, ui_host_port=48102
    )
    requested_urls = health_responses(200)

    assert process.healthy
    assert requested_urls == ["http://127.0.0.1:48101/health", "http://127.0.0.1:48102/health"]


def test_docker_start_waits_until_published_ports_respond(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, health_responses: Callable[..., list[str]]
):
    process = glow_process.GlowDockerProcess(tmp_path / "docker-compose.yaml", SolutionProtocol, api_host_port=48101)
    monkeypatch.setattr(process, "_extract_up_command", lambda: ["docker", "compose", "up"])
    monkeypatch.setattr(process, "_extend_env", lambda: {})
    monkeypatch.setattr(subprocess, "check_output", lambda *_args, **_kwargs: "")
    monkeypatch.setattr(glow_process.GlowDockerInstance, "define_container_id", lambda _self: None)
    connection_refused = httpx2.ConnectError("published port not ready")
    health_responses(*[connection_refused] * (glow_process.HEALTH_CHECK_TRIES + 5), 200)

    process.start()


def test_docker_start_fails_when_published_ports_never_respond(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, health_responses: Callable[..., list[str]]
):
    process = glow_process.GlowDockerProcess(tmp_path / "docker-compose.yaml", SolutionProtocol, api_host_port=48101)
    monkeypatch.setattr(process, "_extract_up_command", lambda: ["docker", "compose", "up"])
    monkeypatch.setattr(process, "_extend_env", lambda: {})
    monkeypatch.setattr(subprocess, "check_output", lambda *_args, **_kwargs: "")
    health_responses(httpx2.ConnectError("published port not ready"))

    with pytest.raises(RuntimeError, match="not reachable from the host"):
        process.start()


def test_desktop_startup_errors_are_unhealthy_even_if_server_responds(
    tmp_path: Path, health_responses: Callable[..., list[str]]
):
    instance = glow_process.GlowApiInstance("solution", tmp_path, process_port=48101)
    instance.startup_errors.append("Port already in use.")
    health_responses(200)

    assert not instance.healthy


def test_desktop_health_read_does_not_record_startup_errors(tmp_path: Path, health_responses: Callable[..., list[str]]):
    instance = glow_process.GlowApiInstance("solution", tmp_path, process_port=48101)
    health_responses(httpx2.ConnectError("process stopped"))

    assert not instance.healthy
    assert not instance.healthy
    assert instance.startup_errors == []
