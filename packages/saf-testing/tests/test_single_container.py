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

from contextlib import contextmanager
from pathlib import Path
import runpy
import shutil
from threading import Thread
import time
from types import SimpleNamespace
import urllib.request

import pytest
import yaml

from ansys.saf.glow.client import Deployment
from ansys.saf.testing._solution.end_to_end import glow_process
from ansys.saf.testing._solution.end_to_end import glow_server
from ansys.saf.testing._solution.end_to_end._typing import SolutionProtocol
from ansys.saf.testing._solution.end_to_end.glow_server import _get_glow_docker_process
from ansys.saf.testing._solution.end_to_end.log_manager import LogContainer
from ansys.saf.testing._solution.end_to_end.glow_execution_configurations import (
    BaseGlowConfiguration,
    EnvVars,
    HpsTokenPassThroughAuth,
    Ports,
    WithGrpcCertificates,
)


class ScopedConfiguration(BaseGlowConfiguration):
    @property
    def env_vars_to_configure(self) -> EnvVars:
        return EnvVars(
            env_vars={"COMMON": "common", "API_ONLY": "api", "UI_ONLY": "ui", "REMOVE": None},
            only_api=["API_ONLY"],
            only_ui=["UI_ONLY"],
        )

    @property
    def ports_to_expose(self) -> Ports:
        return Ports(api=["10001:10001"], ui=["10002:10002"])


@pytest.mark.parametrize(
    ("ui_enabled", "expected_urls"),
    [
        (False, ["http://127.0.0.1:50000/health"]),
        (True, ["http://127.0.0.1:50000/health", "http://127.0.0.1:50001/health"]),
    ],
)
def test_health_check_uses_supervisor_programs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ui_enabled: bool, expected_urls: list[str]
):
    script = Path(glow_server.__file__).parent / "container" / "health_single.py"
    shutil.copy(script, tmp_path / "health.py")
    (tmp_path / "supervisord.conf").write_text(
        "[program:api]\ncommand=uvicorn --workers %(ENV_GLOW_API_NUMBER_OF_WORKERS)s\n"
        + ("[program:ui]\ncommand=gunicorn\n" if ui_enabled else "")
    )
    monkeypatch.delenv("GLOW_TEST_UI_ENABLED", raising=False)
    requested_urls = []

    @contextmanager
    def open_url(url: str, timeout: int):
        requested_urls.append(url)
        yield SimpleNamespace(status=200)

    monkeypatch.setattr(urllib.request, "urlopen", open_url)
    runpy.run_path(str(tmp_path / "health.py"))
    assert requested_urls == expected_urls


def test_health_check_fails_without_supervisor_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    script = Path(glow_server.__file__).parent / "container" / "health_single.py"
    shutil.copy(script, tmp_path / "health.py")
    monkeypatch.delenv("GLOW_TEST_UI_ENABLED", raising=False)
    with pytest.raises(FileNotFoundError):
        runpy.run_path(str(tmp_path / "health.py"))


def test_multicontainer_api_has_explicit_entrypoint():
    compose_file = Path(glow_server.__file__).parent / "container" / "docker-compose.yaml"
    services = yaml.safe_load(compose_file.read_text())["services"]
    assert services["my-solution-api"]["entrypoint"] == [
        "python",
        "-m",
        "uvicorn",
        "ansys.saf.glow.api:app",
        "--host",
        "0.0.0.0",
        "--port",
        "50000",
        "--workers",
        "${GLOW_API_NUMBER_OF_WORKERS}",
    ]
    assert "command" not in services["my-solution-api"]


@pytest.mark.parametrize("deployment_type", [Deployment.MultiContainer, Deployment.SingleContainer])
@pytest.mark.parametrize("use_root_path", [False, True])
def test_container_fixture_configures_uvicorn_root_path(
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    deployment_type: Deployment,
    use_root_path: bool,
):
    monkeypatch.setattr(glow_process, "DEFAULT_CONFIGURATIONS", [])
    solution = tmp_path / "example"
    solution.mkdir()
    process = _get_glow_docker_process(
        tmp_path_factory=tmp_path_factory,
        instance_system_type=None,
        hps_port=None,
        pim_port=None,
        deployment_type=deployment_type,
        session_unique_id="test",
        worker_id="master",
        ui_enabled=False,
        solution_type=SolutionProtocol,
        solution_dir=solution,
        solution_api_port=48101,
        solution_ui_port=None,
        debug_mode_override=False,
        use_root_path=use_root_path,
    )
    assert "GLOW_TEST_ROOT_PATH" not in (process.solution_dir / ".env").read_text()
    if deployment_type == Deployment.MultiContainer:
        compose = yaml.safe_load(process.docker_compose_file.read_text())
        entrypoint = compose["services"]["my-solution-api"]["entrypoint"]
        if use_root_path:
            assert entrypoint[-2:] == ["--root-path", "/api"]
        else:
            assert "--root-path" not in entrypoint
    else:
        assert isinstance(process, glow_process.GlowSingleContainerProcess)
        monkeypatch.setattr(glow_process.GlowDockerProcess, "start", lambda self: None)
        try:
            process.start()
            supervisor = (process.solution_dir / "glow-test" / "supervisord.conf").read_text()
            api_command = next(line for line in supervisor.splitlines() if line.startswith("command="))
            assert ("--root-path /api" in api_command) == use_root_path
            assert "GLOW_TEST_ROOT_PATH" not in api_command
        finally:
            process._stop_log_threads()


def test_single_container_configuration_targets_one_service(tmp_path: Path):
    config = ScopedConfiguration(Deployment.SingleContainer)
    override = tmp_path / "override.yaml"
    config.setup(compose_override_file=override)
    services = yaml.safe_load(override.read_text().replace("!reset null", "null"))["services"]
    assert list(services) == ["my-solution"]
    assert services["my-solution"]["ports"] == ["10001:10001", "10002:10002"]
    assert services["my-solution"]["environment"] == {
        "COMMON": "common",
        "API_ONLY": "api",
        "UI_ONLY": "ui",
        "REMOVE": None,
    }
    assert "REMOVE: !reset null" in override.read_text()


def test_multicontainer_hps_auth_trusts_ca_in_api_and_ui(tmp_path: Path):
    auth_file = tmp_path / "auth.yaml"
    certs_file = tmp_path / "certs.yaml"
    HpsTokenPassThroughAuth(Deployment.MultiContainer).setup(compose_override_file=auth_file)
    WithGrpcCertificates(Deployment.MultiContainer, tmp_path).setup(compose_override_file=certs_file)

    auth_services = yaml.safe_load(auth_file.read_text())["services"]
    cert_services = yaml.safe_load(certs_file.read_text())["services"]
    for service in ("my-solution-api", "my-solution-ui"):
        assert auth_services[service]["environment"]["SSL_CERT_FILE"] == "/certs/ca.crt"
        assert f"{tmp_path.as_posix()}:/certs:ro" in cert_services[service]["volumes"]


@pytest.mark.parametrize("ui_enabled", [False, True])
def test_single_container_process_ports_and_instance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ui_enabled: bool):
    monkeypatch.setattr(glow_process, "DEFAULT_CONFIGURATIONS", [])
    process = glow_process.GlowSingleContainerProcess(
        tmp_path / "docker-compose.yaml", object, ui_enabled=ui_enabled, api_host_port=48101, ui_host_port=48102
    )
    assert len(process._containers) == 1
    assert process.solution_api_port == 48101
    assert process.solution_ui_port == (48102 if ui_enabled else None)
    assert process.base_ui_url == ("http://127.0.0.1:48102" if ui_enabled else None)
    assert process.deployment_type == Deployment.SingleContainer


def test_fixture_prepares_api_only_single_container(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(glow_process, "DEFAULT_CONFIGURATIONS", [])
    solution = tmp_path / "example"
    solution.mkdir()
    process = _get_glow_docker_process(
        tmp_path_factory=tmp_path_factory,
        instance_system_type=None,
        hps_port=None,
        pim_port=None,
        deployment_type=Deployment.SingleContainer,
        session_unique_id="test",
        worker_id="master",
        ui_enabled=False,
        solution_type=SolutionProtocol,
        solution_dir=solution,
        solution_api_port=48101,
        solution_ui_port=None,
        debug_mode_override=False,
        use_root_path=True,
    )
    assert isinstance(process, glow_process.GlowSingleContainerProcess)
    assert "${GLOW_DOCKER_UI_PORT" not in process.docker_compose_file.read_text()
    assert "GLOW_TEST_DIR" not in (process.solution_dir / ".env").read_text()
    compose = yaml.safe_load(process.docker_compose_file.read_text())
    assert "./glow-test:/glow-test/" in compose["services"]["my-solution"]["volumes"]
    assert (process.solution_dir / "glow-test" / "health.py").is_file()
    assert compose["services"]["my-solution"]["entrypoint"] == [
        "supervisord",
        "-n",
        "-c",
        "/glow-test/supervisord.conf",
    ]


def test_single_container_reads_service_logs_from_mounted_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(glow_process, "DEFAULT_CONFIGURATIONS", [])
    process = glow_process.GlowSingleContainerProcess(tmp_path / "docker-compose.yaml", object, ui_enabled=True)

    def start(_self: glow_process.GlowDockerProcess):
        (tmp_path / "glow-test" / "api.log").write_text("API message\n")
        (tmp_path / "glow-test" / "ui.log").write_text("UI message\n")

    monkeypatch.setattr(glow_process.GlowDockerProcess, "start", start)
    monkeypatch.setattr(glow_process.GlowDockerProcess, "stop", lambda self, clean_volumes=True: None)
    try:
        process.start()
    finally:
        process._stop_log_threads()
    assert process.api_output == ["API message\n"]
    assert process.ui_output == ["UI message\n"]


def test_single_container_combined_output_waits_for_new_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(glow_process, "DEFAULT_CONFIGURATIONS", [])
    process = glow_process.GlowSingleContainerProcess(tmp_path / "docker-compose.yaml", object, api_host_port=48101)

    def append_line():
        time.sleep(0.2)
        process.api_output.append("late log line")

    thread = Thread(target=append_line)
    thread.start()
    try:
        assert process.text_in_output("late log line", timeout=1)
    finally:
        thread.join()


def test_restart_persists_logs_written_during_shutdown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(glow_process, "DEFAULT_CONFIGURATIONS", [])
    process = glow_process.GlowSingleContainerProcess(tmp_path / "docker-compose.yaml", object)
    log_path = tmp_path / "captured.log"
    process.attach_log_containers([LogContainer(process.get_api_output, log_path)])
    process.api_output.append("before shutdown")

    def stop(clean_volumes: bool = True):
        process.api_output.append("during shutdown")

    def start():
        process.api_output.clear()

    monkeypatch.setattr(process, "stop", stop)
    monkeypatch.setattr(process, "start", start)
    process.restart(wait_seconds=0)
    assert log_path.read_text().count("before shutdown") == 1
    assert log_path.read_text().count("during shutdown") == 1


def test_stop_persists_logs_written_during_shutdown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(glow_process, "DEFAULT_CONFIGURATIONS", [])
    process = glow_process.GlowSingleContainerProcess(tmp_path / "docker-compose.yaml", object)
    log_path = tmp_path / "captured.log"
    process.attach_log_containers([LogContainer(process.get_api_output, log_path)])

    def stop(_self: glow_process.GlowDockerProcess, clean_volumes: bool = True):
        process.api_output.append("during shutdown")

    monkeypatch.setattr(glow_process.GlowDockerProcess, "stop", stop)
    process.stop()
    assert "during shutdown" in log_path.read_text()


def test_failed_start_cleans_up_containers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(glow_process, "DEFAULT_CONFIGURATIONS", [])
    process = glow_process.GlowSingleContainerProcess(tmp_path / "docker-compose.yaml", object)
    stopped = []

    def fail(_self: glow_process.GlowDockerProcess):
        raise RuntimeError("startup failed")

    def stop(_self: glow_process.GlowDockerProcess, clean_volumes: bool = True):
        stopped.append(clean_volumes)

    monkeypatch.setattr(glow_process.GlowDockerProcess, "start", fail)
    monkeypatch.setattr(glow_process.GlowDockerProcess, "stop", stop)
    with pytest.raises(RuntimeError, match="startup failed"):
        process.start()
    assert stopped == [True]
