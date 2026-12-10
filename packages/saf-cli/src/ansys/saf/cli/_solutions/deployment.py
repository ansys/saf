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

"""Scaffold container deployment files into an existing solution."""

from dataclasses import dataclass
from pathlib import Path
import tempfile
import tomllib
from typing import Any, Literal, get_args

import click
from cookiecutter.main import cookiecutter  # pyright: ignore[reportMissingTypeStubs, reportUnknownVariableType]
from packaging.version import InvalidVersion, Version

from ansys.saf.cli._config.const import DEPLOYMENTS_TEMPLATE_PATH
from ansys.saf.cli._solutions.backend_detection import (
    SolutionBackend,
    SolutionBackendInfo,
    parse_solution_backend,
)
from ansys.saf.cli._solutions.environment import _get_poetry_version  # pyright: ignore[reportPrivateUsage]
from ansys.saf.cli._utilities.backup import BackupManager
from ansys.saf.cli._utilities.conversion import to_docker_name
from ansys.saf.cli._utilities.solution_modules import resolve_solution_namespace_info

DeploymentType = Literal["single-container", "multi-container"]
DEPLOYMENT_TYPES: tuple[str, ...] = get_args(DeploymentType)
DEFAULT_DEPLOYMENT_TYPE: DeploymentType = "single-container"
DEPLOYMENT_TEMPLATES = ("standalone", "standalone-with-hps", "distributed-deployment-template", "external")
SHARED_FILES = ("Dockerfile", "README.md", "supervisord.conf", "healthcheck.sh")
# Written as Dockerfile for Poetry-based solutions.
POETRY_DOCKERFILE = "Dockerfile.poetry"
BACKUP_SUFFIX = ".bak"
GLOW_PACKAGE = "ansys-saf-glow-engine"
MIN_GLOW_FOR_SINGLE_CONTAINER = Version("2.6.0")
UPGRADE_SDK_COMMANDS = {
    SolutionBackend.UV: "uv lock --upgrade-package ansys-saf-sdk",
    SolutionBackend.POETRY: "poetry update --lock ansys-saf-sdk",
}

FileAction = Literal["created", "unchanged", "replaced"]


@dataclass(frozen=True)
class PlannedFile:
    """One file under ``deployments/`` and whether to create, replace, or leave it."""

    relative_path: str
    content: str
    target: Path
    action: FileAction

    @property
    def backup_path(self) -> Path:
        return self.target.with_name(self.target.name + BACKUP_SUFFIX)


def _render_templates(context: dict[str, Any]) -> dict[str, str]:
    """Render deployment templates with cookiecutter; paths are relative to ``deployments/``."""
    with tempfile.TemporaryDirectory() as baking_path:
        cookiecutter(  # pyright: ignore[reportUnknownVariableType]
            DEPLOYMENTS_TEMPLATE_PATH.as_posix(),
            output_dir=baking_path,
            no_input=True,
            extra_context=context,
        )
        rendered_dir = Path(baking_path) / context["__solution_name"] / "deployments"
        return {
            path.relative_to(rendered_dir).as_posix(): path.read_text(encoding="utf-8")
            for path in rendered_dir.rglob("*")
            if path.is_file()
        }


def _read_solution_version(backend: SolutionBackendInfo) -> str:
    version = backend.project_version
    if not version:
        raise ValueError(f"Could not find the solution version in '{backend.root_dir / 'pyproject.toml'}'.")
    return version


def _read_poetry_version(solution_root_dir: Path) -> str:
    """Return the Poetry release that ``saf install`` uses for this solution."""
    configuration = tomllib.loads((solution_root_dir / "pyproject.toml").read_text(encoding="utf-8"))
    try:
        return _get_poetry_version(configuration)
    except RuntimeError as error:
        raise click.ClickException(
            "pyproject.toml has no Poetry version. Set build-system-version under [build-system-requirements]."
        ) from error


def _build_context(
    solution_name: str,
    solution_root_dir: Path,
    ui_framework: str,
    backend: SolutionBackendInfo,
    namespace_info: tuple[str, str, str],
) -> dict[str, Any]:
    """Return cookiecutter ``extra_context`` for deployment templates."""
    namespace, namespace_path, package_name = namespace_info
    is_poetry = backend.backend is SolutionBackend.POETRY
    return {
        "__solution_name": solution_name,
        "__docker_name": to_docker_name(solution_name, _read_solution_version(backend)),
        "__solution_namespace": namespace,
        "__solution_namespace_path": namespace_path,
        "__solution_module_name": package_name,
        "__ui_framework": ui_framework,
        "__poetry_version": _read_poetry_version(solution_root_dir) if is_poetry else "",
    }


def _action_for(target: Path, content: str) -> FileAction:
    """Classify ``target`` against rendered ``content``."""
    if not target.exists():
        return "created"
    # CRLF on disk still counts as unchanged.
    existing = target.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n")
    if existing == content:
        return "unchanged"
    return "replaced"


def plan_deployment_files(
    solution_name: str,
    solution_root_dir: Path,
    deployment_type: DeploymentType,
    ui_framework: str,
    backend: SolutionBackendInfo,
    namespace_info: tuple[str, str, str],
) -> list[PlannedFile]:
    """Render templates and plan each file; does not write."""
    if deployment_type not in DEPLOYMENT_TYPES:
        raise ValueError(f"Unknown deployment type '{deployment_type}'. Expected one of {DEPLOYMENT_TYPES}.")

    context = _build_context(solution_name, solution_root_dir, ui_framework, backend, namespace_info)
    rendered = _render_templates(context)
    deployments_dir = solution_root_dir / "deployments"

    selected = {relative: rendered[relative] for relative in SHARED_FILES}
    if backend.backend is SolutionBackend.POETRY:
        selected["Dockerfile"] = rendered[POETRY_DOCKERFILE]
    for template in DEPLOYMENT_TEMPLATES:
        selected[f"{template}/.env"] = rendered[f"{template}/.env"]
        selected[f"{template}/compose.yaml"] = rendered[f"{template}/compose.{deployment_type}.yaml"]

    planned: list[PlannedFile] = []
    for relative, content in selected.items():
        target = deployments_dir / relative
        planned.append(
            PlannedFile(
                relative_path=f"deployments/{relative}",
                content=content,
                target=target,
                action=_action_for(target, content),
            )
        )
    return planned


def _check_backups_are_free(planned: list[PlannedFile]) -> None:
    """Raise if a replace would overwrite an existing ``.bak`` file."""
    conflicts = [file.backup_path for file in planned if file.action == "replaced" and file.backup_path.exists()]
    if conflicts:
        listed = "\n".join(f"  {path}" for path in conflicts)
        raise FileExistsError(
            "Backup files already exist, so no deployment file was changed. "
            "Move or delete them and run the command again:\n"
            f"{listed}"
        )


def apply_deployment_plan(
    solution_root_dir: Path,
    solution_package_name: str,
    namespace: str,
    planned: list[PlannedFile],
) -> None:
    """Write ``planned``; differing files are renamed to ``.bak`` first."""
    _check_backups_are_free(planned)

    tracked: list[tuple[Path, Path]] = []
    for file in planned:
        if file.action == "unchanged":
            continue
        tracked.append((file.target, solution_root_dir))
        if file.action == "replaced":
            tracked.append((file.backup_path, solution_root_dir))

    with BackupManager(solution_root_dir, solution_package_name, namespace, files_to_backup=tracked):
        for file in planned:
            if file.action == "unchanged":
                continue
            file.target.parent.mkdir(parents=True, exist_ok=True)
            if file.action == "replaced":
                file.target.rename(file.backup_path)
            file.target.write_bytes(file.content.encode("utf-8"))


def _locked_glow_version(backend: SolutionBackendInfo) -> Version:
    """Return the ``ansys-saf-glow-engine`` version in the solution lock file (``uv.lock`` or ``poetry.lock``)."""
    lock_path = backend.lockfile_path
    if not lock_path.is_file():
        raise click.ClickException(
            f"{lock_path.name} was not found in this solution. "
            "single-container needs ansys-saf-glow-engine 2.6.0 or newer in that file."
        )
    # uv and poetry locks both list their packages under [[package]], so one parse would read either
    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    for package in lock.get("package", []):
        if package.get("name") != GLOW_PACKAGE:
            continue
        version = package.get("version")
        if not isinstance(version, str):
            break
        try:
            return Version(version)
        except InvalidVersion:
            break
    raise click.ClickException(
        f"{lock_path.name} has no ansys-saf-glow-engine version. single-container needs 2.6.0 or newer."
    )


def require_single_container_glow(backend: SolutionBackendInfo, deployment_type: DeploymentType) -> None:
    """Stop single-container when the locked glow release is older than 2.6.0."""
    if deployment_type != "single-container":
        return
    version = _locked_glow_version(backend)
    if version < MIN_GLOW_FOR_SINGLE_CONTAINER:
        raise click.ClickException(
            f"{backend.lockfile_path.name} has ansys-saf-glow-engine {version}. "
            "single-container needs 2.6.0 or newer.\n"
            "Upgrade ansys-saf-sdk in this solution, then run saf add-deployment again:\n"
            f"{UPGRADE_SDK_COMMANDS[backend.backend]}"
        )


def add_deployment_to_solution(
    solution_name: str,
    solution_root_dir: Path,
    deployment_type: DeploymentType,
    ui_framework: str,
) -> list[PlannedFile]:
    """Plan and write deployment files for ``deployment_type``."""
    backend = parse_solution_backend(solution_root_dir)
    require_single_container_glow(backend, deployment_type)
    namespace_info = resolve_solution_namespace_info(solution_root_dir)
    namespace, _, package_name = namespace_info
    planned = plan_deployment_files(
        solution_name, solution_root_dir, deployment_type, ui_framework, backend, namespace_info
    )
    apply_deployment_plan(solution_root_dir, package_name, namespace, planned)
    return planned
