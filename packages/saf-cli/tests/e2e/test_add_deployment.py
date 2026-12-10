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

"""End-to-end tests of ``saf add-deployment``.

These tests run the CLI and check its prompts, output, exit codes and written files. The file contents are covered by
the unit tests, and building and running the deployments by ``test_solution_deployment.py``.
"""

from pathlib import Path
import re

import pytest

from ansys.saf.cli._config.const import UI_FRAMEWORKS
from ansys.saf.cli._solutions.deployment import DEPLOYMENT_TEMPLATES, DEPLOYMENT_TYPES
from tests.e2e.conftest import NewSolution
from tests.e2e.saf_process import SAFProcess
from tests.outcome_checks import EXPECTED_DEPLOYMENT_STRUCTURE, check_deployment_structure

SOLUTION_NAME = "deploy_solution"
COMPOSE_FILES = {f"deployments/{template}/compose.yaml" for template in DEPLOYMENT_TEMPLATES}


def _create_solution(new_solution: NewSolution, cwd: Path, ui_framework: str = "dash") -> Path:
    new_solution(
        ["--solution-name", SOLUTION_NAME, "--namespace", "saf.solutions", "--ui-framework", ui_framework],
        input_str="\n",
        cwd=cwd,
    )
    return cwd / SOLUTION_NAME


def _add_deployment(
    args: list[str],
    cwd: Path | None = None,
    input_str: str = "",
    expected_return_code: int = 0,
) -> SAFProcess:
    return SAFProcess.run(
        ["add-deployment", *args],
        cwd=cwd,
        input_str=input_str,
        expected_return_code=expected_return_code,
    )


def _file_actions(process: SAFProcess) -> dict[str, str]:
    """Parse the ``<path>: <action>`` lines printed by ``saf add-deployment``.

    The first line can also hold the answered prompts, so the path is searched anywhere in the line.
    """
    actions: dict[str, str] = {}
    for line in process.output:
        match = re.search(r"(deployments/\S+): (created|unchanged|replaced)\b", line)
        if match:
            actions[match.group(1)] = match.group(2)
    return actions


def _set_locked_glow_version(solution_dir: Path, version: str) -> None:
    lock = solution_dir / "uv.lock"
    current = 'name = "ansys-saf-glow-engine"\nversion = "2.6.0"'
    text = lock.read_text(encoding="utf-8")
    assert current in text
    lock.write_text(text.replace(current, f'name = "ansys-saf-glow-engine"\nversion = "{version}"', 1), "utf-8")


def test_add_deployment_default(tmp_path: Path, new_solution: NewSolution):
    """Accepting the defaults of every prompt writes a single-container deployment."""
    solution_dir = _create_solution(new_solution, tmp_path)

    p = _add_deployment([SOLUTION_NAME], input_str="\n\n")

    output = "\n".join(p.output)
    assert "What is the deployment type? (single-container, multi-container) [single-container]:" in output
    assert "Choose UI framework [dash]:" in output
    assert _file_actions(p) == dict.fromkeys(EXPECTED_DEPLOYMENT_STRUCTURE, "created")
    check_deployment_structure(solution_dir)
    compose = (solution_dir / "deployments" / "standalone" / "compose.yaml").read_text(encoding="utf-8")
    assert "GLOW_DEPLOYMENT=SingleContainer" in compose


@pytest.mark.parametrize("ui_framework", UI_FRAMEWORKS)
@pytest.mark.parametrize("deployment_type", DEPLOYMENT_TYPES)
def test_add_deployment_with_options(
    tmp_path: Path,
    new_solution: NewSolution,
    deployment_type: str,
    ui_framework: str,
):
    """Passing ``--type`` and ``--ui-framework`` writes every deployment file without prompting."""
    solution_dir = _create_solution(new_solution, tmp_path, ui_framework=ui_framework)

    p = _add_deployment([SOLUTION_NAME, "--type", deployment_type, "--ui-framework", ui_framework])

    assert "?" not in "\n".join(p.output)
    assert _file_actions(p) == dict.fromkeys(EXPECTED_DEPLOYMENT_STRUCTURE, "created")
    check_deployment_structure(solution_dir)


def test_add_deployment_from_solution_dir(tmp_path: Path, new_solution: NewSolution):
    """Leaving SOLUTION empty uses the current working directory as the solution root dir."""
    solution_dir = _create_solution(new_solution, tmp_path)

    _add_deployment(["--type", "multi-container", "--ui-framework", "dash"], cwd=solution_dir)

    check_deployment_structure(solution_dir)


def test_add_deployment_twice_leaves_files_unchanged(tmp_path: Path, new_solution: NewSolution):
    solution_dir = _create_solution(new_solution, tmp_path)
    args = [SOLUTION_NAME, "--type", "single-container", "--ui-framework", "dash"]
    _add_deployment(args)

    p = _add_deployment(args)

    assert _file_actions(p) == dict.fromkeys(EXPECTED_DEPLOYMENT_STRUCTURE, "unchanged")
    check_deployment_structure(solution_dir)


def test_add_deployment_switching_type_backs_up_compose_files(tmp_path: Path, new_solution: NewSolution):
    """Switching type replaces only the compose files and keeps the previous ones as ``.bak``."""
    solution_dir = _create_solution(new_solution, tmp_path)
    _add_deployment([SOLUTION_NAME, "--type", "multi-container", "--ui-framework", "dash"])

    p = _add_deployment([SOLUTION_NAME, "--type", "single-container", "--ui-framework", "dash"])

    actions = _file_actions(p)
    assert {path for path, action in actions.items() if action == "replaced"} == COMPOSE_FILES
    assert {path for path, action in actions.items() if action == "unchanged"} == (
        set(EXPECTED_DEPLOYMENT_STRUCTURE) - COMPOSE_FILES
    )
    assert "previous version moved to .bak" in "\n".join(p.output)
    check_deployment_structure(solution_dir, expected_backups=COMPOSE_FILES)


def test_add_deployment_existing_backup_blocks_every_write(tmp_path: Path, new_solution: NewSolution):
    solution_dir = _create_solution(new_solution, tmp_path)
    _add_deployment([SOLUTION_NAME, "--type", "multi-container", "--ui-framework", "dash"])
    (solution_dir / "deployments" / "standalone" / "compose.yaml.bak").write_text("keep me\n", encoding="utf-8")
    before = {path: path.read_bytes() for path in (solution_dir / "deployments").rglob("*") if path.is_file()}

    p = _add_deployment(
        [SOLUTION_NAME, "--type", "single-container", "--ui-framework", "dash"],
        expected_return_code=1,
    )

    assert "Backup files already exist, so no deployment file was changed." in "\n".join(p.output)
    after = {path: path.read_bytes() for path in (solution_dir / "deployments").rglob("*") if path.is_file()}
    assert after == before


def test_add_deployment_single_container_requires_recent_glow(tmp_path: Path, new_solution: NewSolution):
    solution_dir = _create_solution(new_solution, tmp_path)
    _set_locked_glow_version(solution_dir, "2.5.0")

    p = _add_deployment(
        [SOLUTION_NAME, "--type", "single-container", "--ui-framework", "dash"],
        expected_return_code=1,
    )

    output = "\n".join(p.output)
    assert "uv.lock has ansys-saf-glow-engine 2.5.0. single-container needs 2.6.0 or newer." in output
    assert "uv lock --upgrade-package ansys-saf-sdk" in output
    assert "Traceback" not in output
    assert not (solution_dir / "deployments").exists()


def test_add_deployment_unknown_solution(tmp_path: Path, mock_appdata: Path):
    p = _add_deployment(
        ["unknown_solution", "--type", "single-container", "--ui-framework", "dash"],
        cwd=tmp_path,
        expected_return_code=1,
    )

    assert "unknown_solution" in "\n".join(p.output)
    assert not (tmp_path / "deployments").exists()
