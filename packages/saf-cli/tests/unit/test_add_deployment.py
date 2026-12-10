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

from pathlib import Path

import click
from click.testing import CliRunner
import pytest

from ansys.saf.cli._cli.main import saf
from ansys.saf.cli._config.const import UI_FRAMEWORKS
from ansys.saf.cli._solutions.deployment import (
    DEPLOYMENT_TEMPLATES,
    DEPLOYMENT_TYPES,
    DeploymentType,
    FileAction,
    PlannedFile,
    add_deployment_to_solution,
)
from ansys.saf.cli._solutions.scaffolding import create_solution
from tests.conftest import prepare_poetry_solution
from tests.outcome_checks import EXPECTED_DEPLOYMENT_STRUCTURE, check_deployment_structure

SOLUTION_NAME = "deploy_solution"
NAMESPACE = "saf.solutions"


def _scaffold(tmp_path: Path, ui_framework: str = "dash") -> Path:
    create_solution(SOLUTION_NAME, "Deploy Solution", ui_framework, NAMESPACE)
    return tmp_path / SOLUTION_NAME


def _deployments(root: Path) -> Path:
    return root / "deployments"


def _actions(results: list[PlannedFile]) -> dict[str, FileAction]:
    return {file.relative_path: file.action for file in results}


def _set_glow_version(root: Path, version: str) -> None:
    lock = root / "uv.lock"
    current = 'name = "ansys-saf-glow-engine"\nversion = "2.6.0"'
    text = lock.read_text(encoding="utf-8")
    assert current in text
    lock.write_text(
        text.replace(current, f'name = "ansys-saf-glow-engine"\nversion = "{version}"', 1), encoding="utf-8"
    )


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
@pytest.mark.parametrize("ui_framework", UI_FRAMEWORKS)
@pytest.mark.parametrize("deployment_type", DEPLOYMENT_TYPES)
def test_add_deployment_creates_all_files(tmp_path: Path, deployment_type: DeploymentType, ui_framework: str):
    root = _scaffold(tmp_path, ui_framework=ui_framework)

    results = add_deployment_to_solution(SOLUTION_NAME, root, deployment_type, ui_framework)

    assert {file.action for file in results} == {"created"}
    assert sorted(file.relative_path for file in results) == sorted(EXPECTED_DEPLOYMENT_STRUCTURE)
    check_deployment_structure(root)


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_single_and_multi_use_the_same_dockerfile(tmp_path: Path):
    root = _scaffold(tmp_path)
    add_deployment_to_solution(SOLUTION_NAME, root, "single-container", "dash")
    single_dockerfile = (_deployments(root) / "Dockerfile").read_bytes()

    results = add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")

    assert _actions(results)["deployments/Dockerfile"] == "unchanged"
    assert (_deployments(root) / "Dockerfile").read_bytes() == single_dockerfile
    assert "AS solution_api" in single_dockerfile.decode()
    assert "AS solution_ui" in single_dockerfile.decode()
    assert "FROM solution_ui AS solution_app" in single_dockerfile.decode()
    assert 'ARG EXTRAS=""' in single_dockerfile.decode()
    assert "ansys-saf-sdk[${sdk_extras}]" in single_dockerfile.decode()


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_single_container_compose_has_one_app_service(tmp_path: Path):
    root = _scaffold(tmp_path)

    add_deployment_to_solution(SOLUTION_NAME, root, "single-container", "dash")

    for template in DEPLOYMENT_TEMPLATES:
        content = (_deployments(root) / template / "compose.yaml").read_text(encoding="utf-8")
        assert "  app:" in content
        assert "GLOW_DEPLOYMENT=SingleContainer" in content
        assert "  api:" not in content
        if template != "external":
            # external pulls prebuilt images, so it has no build target
            assert "target: solution_app" in content
            assert "target: solution_api" not in content


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_multi_container_compose_has_api_and_ui_services(tmp_path: Path):
    root = _scaffold(tmp_path)

    add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")

    content = (_deployments(root) / "standalone" / "compose.yaml").read_text(encoding="utf-8")
    assert "  api:" in content
    assert "  ui:" in content
    assert "target: solution_api" in content
    assert "target: solution_ui" in content
    assert "GLOW_DEPLOYMENT=SingleContainer" not in content
    assert "  app:" not in content


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_hps_compose_files_pass_extras_build_arg(tmp_path: Path):
    root = _scaffold(tmp_path)

    add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")

    for template in ("standalone-with-hps", "distributed-deployment-template"):
        content = (_deployments(root) / template / "compose.yaml").read_text(encoding="utf-8")
        assert 'EXTRAS: "hps"' in content


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_rendered_files_have_the_docker_name_and_namespace(tmp_path: Path):
    root = _scaffold(tmp_path)

    add_deployment_to_solution(SOLUTION_NAME, root, "single-container", "dash")

    env_content = (_deployments(root) / "standalone" / ".env").read_text(encoding="utf-8")
    assert "APP_NAME=deploy-solution_0-0-0" in env_content
    assert "{{" not in env_content
    compose = (_deployments(root) / "standalone" / "compose.yaml").read_text(encoding="utf-8")
    assert "{{" not in compose
    assert "{%" not in compose


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_identical_files_are_left_unchanged_without_backup(tmp_path: Path):
    root = _scaffold(tmp_path)
    add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")

    results = add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")

    assert {file.action for file in results} == {"unchanged"}
    assert not list(_deployments(root).rglob("*.bck"))
    check_deployment_structure(root)


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_crlf_checkout_of_identical_file_is_unchanged(tmp_path: Path):
    root = _scaffold(tmp_path)
    add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")
    dockerfile = _deployments(root) / "Dockerfile"
    dockerfile.write_bytes(dockerfile.read_bytes().replace(b"\n", b"\r\n"))

    results = add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")

    assert _actions(results)["deployments/Dockerfile"] == "unchanged"
    assert not dockerfile.with_name("Dockerfile.bck").exists()


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_differing_file_is_moved_to_bck_and_replaced(tmp_path: Path):
    root = _scaffold(tmp_path)
    add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")
    env_file = _deployments(root) / "standalone" / ".env"
    env_file.write_text("MY_CUSTOM_SETTING=1\n", encoding="utf-8")

    results = add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")

    assert _actions(results)["deployments/standalone/.env"] == "replaced"
    assert (_deployments(root) / "standalone" / ".env.bck").read_text(encoding="utf-8") == "MY_CUSTOM_SETTING=1\n"
    assert "APP_NAME=" in env_file.read_text(encoding="utf-8")
    check_deployment_structure(root, expected_backups={"deployments/standalone/.env"})


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_switching_type_replaces_compose_and_keeps_shared_files(tmp_path: Path):
    root = _scaffold(tmp_path)
    add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")

    results = _actions(add_deployment_to_solution(SOLUTION_NAME, root, "single-container", "dash"))

    compose_files = {f"deployments/{template}/compose.yaml" for template in DEPLOYMENT_TEMPLATES}
    assert {path for path, action in results.items() if action == "replaced"} == compose_files
    assert results["deployments/Dockerfile"] == "unchanged"
    check_deployment_structure(root, expected_backups=compose_files)


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_existing_backup_blocks_every_write(tmp_path: Path):
    root = _scaffold(tmp_path)
    add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")
    dockerfile = _deployments(root) / "Dockerfile"
    dockerfile.write_text("# my edits\n", encoding="utf-8")
    env_file = _deployments(root) / "standalone" / ".env"
    env_file.write_text("MY_CUSTOM_SETTING=1\n", encoding="utf-8")
    existing_backup = env_file.with_name(".env.bck")
    existing_backup.write_text("keep me\n", encoding="utf-8")

    with pytest.raises(FileExistsError):
        add_deployment_to_solution(SOLUTION_NAME, root, "single-container", "dash")

    assert dockerfile.read_text(encoding="utf-8") == "# my edits\n"
    assert env_file.read_text(encoding="utf-8") == "MY_CUSTOM_SETTING=1\n"
    assert existing_backup.read_text(encoding="utf-8") == "keep me\n"


def _fail_on_nth_write(monkeypatch: pytest.MonkeyPatch, n: int) -> None:
    """Make the ``n``-th ``Path.write_bytes`` call raise, as a disk or permission error would."""
    original = Path.write_bytes
    calls = {"count": 0}

    def write_bytes(self: Path, data: bytes) -> int:
        calls["count"] += 1
        if calls["count"] == n:
            raise OSError("disk full")
        return original(self, data)

    monkeypatch.setattr(Path, "write_bytes", write_bytes)


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_failed_write_on_new_solution_leaves_no_deployments_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = _scaffold(tmp_path)
    _fail_on_nth_write(monkeypatch, 6)

    with pytest.raises(OSError, match="disk full"):
        add_deployment_to_solution(SOLUTION_NAME, root, "single-container", "dash")

    assert not _deployments(root).exists()


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_no_ui_solution_omits_ui_from_dockerfile_and_compose(tmp_path: Path):
    root = _scaffold(tmp_path, ui_framework="none")
    compose_path = _deployments(root) / "standalone" / "compose.yaml"

    add_deployment_to_solution(SOLUTION_NAME, root, "single-container", "none")

    dockerfile = (_deployments(root) / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM solution_api AS solution_app" in dockerfile
    supervisord = (_deployments(root) / "supervisord.conf").read_text(encoding="utf-8")
    assert "[program:ui]" not in supervisord
    healthcheck = (_deployments(root) / "healthcheck.sh").read_text(encoding="utf-8")
    assert "UI_PORT" not in healthcheck
    assert "50001" not in compose_path.read_text(encoding="utf-8")

    add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "none")

    assert "  ui:" not in compose_path.read_text(encoding="utf-8")


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_unknown_deployment_type_is_rejected(tmp_path: Path):
    root = _scaffold(tmp_path)

    with pytest.raises(ValueError, match="Unknown deployment type"):
        add_deployment_to_solution(SOLUTION_NAME, root, "triple-container", "dash")  # pyright: ignore[reportArgumentType]


def _scaffold_poetry(tmp_path: Path, ui_framework: str = "dash", glow_version: str | None = "2.6.0") -> Path:
    """Scaffold a solution and convert it to Poetry, with a ``poetry.lock`` that locks ``glow_version``."""
    root = _scaffold(tmp_path, ui_framework=ui_framework)
    prepare_poetry_solution(root)
    packages = '[[package]]\nname = "ansys-saf-sdk"\nversion = "0.8.0"\n'
    if glow_version is not None:
        packages += f'\n[[package]]\nname = "ansys-saf-glow-engine"\nversion = "{glow_version}"\n'
    (root / "poetry.lock").write_text(packages, encoding="utf-8")
    return root


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
@pytest.mark.parametrize("ui_framework", UI_FRAMEWORKS)
@pytest.mark.parametrize("deployment_type", DEPLOYMENT_TYPES)
def test_poetry_solution_gets_a_poetry_dockerfile(tmp_path: Path, deployment_type: DeploymentType, ui_framework: str):
    root = _scaffold_poetry(tmp_path, ui_framework=ui_framework)

    results = add_deployment_to_solution(SOLUTION_NAME, root, deployment_type, ui_framework)

    assert {file.action for file in results} == {"created"}
    check_deployment_structure(root)
    dockerfile = (_deployments(root) / "Dockerfile").read_text(encoding="utf-8")
    assert "pip install poetry==2.5.1" in dockerfile
    assert "COPY ../../pyproject.toml ../../poetry.lock /app/" in dockerfile
    assert "RUN poetry install\n" in dockerfile
    assert "ENTRYPOINT poetry run python -m uvicorn ansys.saf.glow.api:app" in dockerfile
    assert "RUN poetry install --only ui\n" in dockerfile
    assert "uv" not in dockerfile.replace("uvicorn", "")
    for stage in ("AS solution_api", "AS solution_ui", "AS solution_app"):
        assert stage in dockerfile
    assert "{{" not in dockerfile
    assert "{%" not in dockerfile


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_poetry_dockerfile_uses_the_pinned_poetry_version(tmp_path: Path):
    root = _scaffold_poetry(tmp_path)
    pyproject = root / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text(encoding="utf-8").replace(
            'build-system-version = "2.5.1"', 'build-system-version = "2.4.0"'
        ),
        encoding="utf-8",
    )

    add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")

    assert "pip install poetry==2.4.0" in (_deployments(root) / "Dockerfile").read_text(encoding="utf-8")


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_poetry_solution_without_poetry_version_stops(tmp_path: Path):
    root = _scaffold_poetry(tmp_path)
    pyproject = root / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text(encoding="utf-8").replace('build-system-version = "2.5.1"', ""),
        encoding="utf-8",
    )

    with pytest.raises(click.ClickException, match="pyproject.toml has no Poetry version"):
        add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")

    assert not _deployments(root).exists()


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_poetry_single_container_stops_when_locked_glow_is_older_than_2_6(tmp_path: Path):
    root = _scaffold_poetry(tmp_path, glow_version="2.5.0")

    with pytest.raises(click.ClickException) as error:
        add_deployment_to_solution(SOLUTION_NAME, root, "single-container", "dash")

    assert "poetry.lock has ansys-saf-glow-engine 2.5.0" in error.value.message
    assert "poetry update --lock ansys-saf-sdk" in error.value.message
    assert "uv lock" not in error.value.message
    assert not _deployments(root).exists()


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_single_container_stops_when_locked_glow_is_older_than_2_6(tmp_path: Path):
    root = _scaffold(tmp_path)
    _set_glow_version(root, "2.5.0")

    with pytest.raises(click.ClickException, match="uv lock --upgrade-package ansys-saf-sdk"):
        add_deployment_to_solution(SOLUTION_NAME, root, "single-container", "dash")

    assert not _deployments(root).exists()


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_multi_container_writes_when_locked_glow_is_older_than_2_6(tmp_path: Path):
    root = _scaffold(tmp_path)
    _set_glow_version(root, "2.5.0")

    results = add_deployment_to_solution(SOLUTION_NAME, root, "multi-container", "dash")

    assert {file.action for file in results} == {"created"}
    content = (_deployments(root) / "standalone" / "compose.yaml").read_text(encoding="utf-8")
    assert "GLOW_DEPLOYMENT=DockerCompose" in content


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_single_container_stops_when_uv_lock_is_missing(tmp_path: Path):
    root = _scaffold(tmp_path)
    (root / "uv.lock").unlink()

    with pytest.raises(click.ClickException, match="uv.lock was not found"):
        add_deployment_to_solution(SOLUTION_NAME, root, "single-container", "dash")

    assert not _deployments(root).exists()


@pytest.mark.usefixtures("tmp_path_as_working_dir", "mock_appdata")
def test_add_deployment_command_prints_the_upgrade_and_writes_nothing(tmp_path: Path):
    root = _scaffold(tmp_path)
    _set_glow_version(root, "2.5.0")

    result = CliRunner().invoke(
        saf,
        ["add-deployment", str(root), "--type", "single-container", "--ui-framework", "dash"],
    )

    assert result.exit_code == 1
    assert "Traceback" not in result.output
    assert "ansys-saf-glow-engine 2.5.0" in result.output
    assert "uv lock --upgrade-package ansys-saf-sdk" in result.output
    assert not _deployments(root).exists()
