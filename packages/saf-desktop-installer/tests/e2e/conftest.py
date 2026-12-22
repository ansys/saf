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

import ast
from collections.abc import Callable, Generator
import configparser
import ctypes
import getpass
import json
import locale
import logging
import os
from pathlib import Path
import platform
import random
import shlex
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Protocol
import venv
import zipfile

from dotenv import set_key
import httpx2
from packaging.markers import Marker
from packaging.version import parse as parse_version
import pytest
from selenium.webdriver.chrome.webdriver import WebDriver
from selenium.webdriver.common.by import By
from tenacity import TryAgain, retry, stop_after_attempt, wait_fixed
import tomlkit

from ansys.saf.desktop.installer.__main__ import _load_filtered_dotenv  # pyright: ignore[reportPrivateUsage]
from ansys.saf.desktop.installer._common.utils import load_toml
from ansys.saf.desktop.installer._package.backend_detection import SolutionBackend, detect_solution_backend
from ansys.saf.desktop.installer._package.download_python import MINIMUM_REQUIRED_VERSIONS
from ansys.saf.desktop.installer._package.solution import SolutionInfo, get_solution_namespace_info
from ansys.saf.desktop.installer.solution_desktop_deployment import (
    SECURITY_MAX_SID_SIZE,
    TARGET_SOLUTIONS_DIRECTORY_NAME,
    WIN_BUILTIN_ADMINISTRATORS_SID,
)
from ansys.saf.testing.common import YieldFixture
from ansys.saf.testing.network import get_random_free_port
from ansys.saf.testing.platform_specific import is_ci_run
from ansys.saf.testing.selenium import (
    wait_for_element_and_click,
    wait_for_element_and_send_text,
    wait_for_partial_text,
    wait_for_text,
)
from tests.e2e.installer_process import SolutionInstallerProcess
from tests.e2e.solution_process import SolutionShortcutProcess
from tests.utils import copy_mock_solution, get_appdata_directory

SOLUTION_DISPLAY_NAME = {
    "my-solution-dash": "My Solution Dash",
    "my-solution-dash-without-portal": "My Solution Dash",
    "my-solution-dash-old": "My Solution Dash Old",
    "my-solution-dash-projects-dashboard": "My Solution Dash Projects Dashboard",
    "projects-dashboard-only": "My Solution Dash Projects Dashboard",
    "synopsys-custom-ns-solution": "Custom NS Solution",
}
SOLUTION_CLASS_NAME = {
    "my-solution-dash": "MySolutionDashSolution",
    "my-solution-dash-without-portal": "MySolutionDashSolution",
    "my-solution-dash-old": "MySolutionDashOldSolution",
    "my-solution-dash-projects-dashboard": "MySolutionDashProjectsDashboardSolution",
    "projects-dashboard-only": "MySolutionDashProjectsDashboardSolution",
    "synopsys-custom-ns-solution": "MyCustomNSSolution",
}
SOLUTION_EXTRA_PACKAGES = {
    "my-solution-dash": {"ansys_saf_desktop_portal": "desktop", "ansys_saf_aspire": "desktop"},
    "my-solution-dash-without-portal": {"ansys_saf_aspire": "desktop"},
    "my-solution-dash-old": {"ansys_saf_desktop_portal": "desktop", "ansys_saf_aspire": "desktop"},
    # projects-dashboard is a locked dependency of the mock; desktop-portal is injected so both are available.
    "my-solution-dash-projects-dashboard": {"ansys_saf_desktop_portal": "desktop", "ansys_saf_aspire": "desktop"},
    "projects-dashboard-only": {"ansys_saf_aspire": "desktop"},
    "synopsys-custom-ns-solution": {"ansys_saf_desktop_portal": "desktop", "ansys_saf_aspire": "desktop"},
}
logger = logging.getLogger(__name__)
# Cache for session solutions
_session_solutions_cache: dict[tuple[SolutionBackend, str], tuple[Path, Path, str, str, str]] = {}


@pytest.fixture(
    scope="session",
    params=[SolutionBackend.UV, SolutionBackend.POETRY],
    ids=lambda backend: backend.value,
)
def solution_backend(request: pytest.FixtureRequest) -> SolutionBackend:
    """Run E2E scenarios against both supported solution backends."""
    return SolutionBackend(request.param)


#################################################### PREREQUISITES ####################################################


@pytest.fixture(scope="class")
def check_gtk_launch_and_xvfb_are_installed():
    if platform.system() == "Linux" and (not shutil.which("gtk-launch") or not shutil.which("xvfb-run")):
        raise RuntimeError(
            "gtk-launch and xvfb need to be installed to execute these tests. Run:\n"
            "sudo apt update\nsudo apt install libgtk-3-bin xvfb",
        )


def only_for_ci(reason: str = "Only run on the CI."):
    return pytest.mark.skipif(not is_ci_run(), reason=reason)


@pytest.fixture
def uv_executable() -> str:
    """Return the UV executable, skipping tests that need it when it is not installed."""
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("UV is required for the portable lock integration test.")
    return uv


################################################# PORTABLE UV PROJECT #################################################


class WritePortableWheel(Protocol):
    def __call__(self, name: str, dependency: str) -> None: ...


@pytest.fixture
def wheelhouse(tmp_path: Path) -> Path:
    """Return an empty ``wheelhouse`` folder next to the portable project."""
    path = tmp_path / "wheelhouse"
    path.mkdir()
    return path


@pytest.fixture
def write_portable_wheel(wheelhouse: Path) -> WritePortableWheel:
    """Return a function writing a minimal ``name`` 1.0 wheel that requires ``dependency`` into the wheelhouse."""

    def write(name: str, dependency: str) -> None:
        distribution = f"{name.replace('-', '_')}-1.0"
        with zipfile.ZipFile(wheelhouse / f"{distribution}-py3-none-any.whl", "w") as wheel:
            wheel.writestr(
                f"{distribution}.dist-info/METADATA",
                f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\nRequires-Dist: {dependency}\n",
            )
            wheel.writestr(
                f"{distribution}.dist-info/WHEEL",
                "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
            )
            wheel.writestr(f"{distribution}.dist-info/RECORD", "")

    return write


@pytest.fixture
def portable_offline_project() -> dict[str, Any]:
    """Return a portable project that depends on ``portable-parent`` and locks offline for this interpreter."""
    return {
        "project": {
            "name": "portable-test",
            "version": "1.0",
            "requires-python": ">=3.11",
            "dependencies": ["portable-parent==1.0"],
        },
        "tool": {
            "uv": {
                "package": False,
                "no-index": True,
                "find-links": ["wheelhouse"],
                "environments": [
                    f"sys_platform == '{sys.platform}' and "
                    f"python_version == '{sys.version_info.major}.{sys.version_info.minor}'",
                ],
            }
        },
    }


###################################################### UTILITIES ######################################################


def find_msg_in_output(msg: str, output: list[str]) -> str | None:
    for line in output:
        if msg in line:
            return line


@pytest.fixture
def copy_assets() -> Generator[None, None, None]:
    """Copy installer UI assets required when launching InstallerUIProcess from source."""
    installer_path = Path(__file__).parent.parent.parent / "src" / "ansys" / "saf" / "desktop" / "installer"
    source_logo_path = installer_path / "_package" / "assets" / "installer_ui_logo.png"
    bootstrap_css_path = installer_path / "_package" / "assets" / "bootstrap.min.css"
    assert source_logo_path.is_file(), f"Source logo not found at {source_logo_path}"
    assert bootstrap_css_path.is_file(), f"Bootstrap css not found at {bootstrap_css_path}"

    destination_dir = installer_path / "assets"
    destination_dir.mkdir(exist_ok=True)
    shutil.copy(source_logo_path, destination_dir / "installer_ui_logo.png")
    shutil.copy(bootstrap_css_path, destination_dir / "bootstrap.min.css")

    yield

    if destination_dir.is_dir():
        shutil.rmtree(destination_dir)


@pytest.fixture
def cleanup_shortcut() -> Generator[list[Path], None, None]:
    """Fixture to track and remove the shortcut file created during the test."""
    shortcuts: list[Path] = []

    yield shortcuts

    for shortcut in shortcuts:
        shortcut.unlink(missing_ok=True)
        # For Linux we need to copy the shortcut to ~/.local/share/applications so that it can be launched
        # using gtk-launch. Here we remove this copy.
        if platform.system() == "Linux":
            apps_path = Path(os.environ.get("HOME", "")) / ".local" / "share" / "applications"
            (apps_path / shortcut.name).unlink(missing_ok=True)


@pytest.fixture
def cleanup_solution_installed_by_root(solution_root_dir: Path) -> Generator[None, None, None]:
    """Fixture to track and remove the solution installed by root during the test."""
    yield
    solution_root_dir = (
        Path("/opt") / "ansys_inc" / TARGET_SOLUTIONS_DIRECTORY_NAME / SOLUTION_CLASS_NAME[solution_root_dir.name]
    )
    if solution_root_dir.is_dir():
        shutil.rmtree(solution_root_dir)


def modify_solution_module_name(solution_root_dir: Path) -> None:
    # Change the solution module name (only applicable to the legacy ansys.solutions mock)
    namespace_root_parts, old_module_name = get_solution_namespace_info(solution_root_dir)
    old_module_path = solution_root_dir / "src" / Path(*namespace_root_parts) / old_module_name
    new_module_name = old_module_name.replace("_", "")
    new_module_path = old_module_path.parent / new_module_name
    shutil.move(old_module_path, new_module_path)
    old_dotted = ".".join([*namespace_root_parts, old_module_name])
    new_dotted = ".".join([*namespace_root_parts, new_module_name])
    # Update the imports in the solution's code
    for path in solution_root_dir.rglob("src/**/*.py"):
        file_path = solution_root_dir / path
        file_path.write_text(file_path.read_text().replace(old_dotted, new_dotted))

    pyproject_path = solution_root_dir / "pyproject.toml"
    pyproject = tomlkit.parse(pyproject_path.read_text(encoding="utf-8"))
    package_data = pyproject.get("tool", {}).get("setuptools", {}).get("package-data")
    old_package = ".".join([*namespace_root_parts, old_module_name])
    new_package = ".".join([*namespace_root_parts, new_module_name])
    if package_data and old_package in package_data:
        package_data[new_package] = package_data.pop(old_package)
        pyproject_path.write_text(tomlkit.dumps(pyproject), encoding="utf-8")


################################################### SOLUTION SETUP ####################################################


def _create_virtual_environment(solution_venv_dir: Path) -> None:
    if solution_venv_dir.is_dir():
        shutil.rmtree(solution_venv_dir)
    solution_venv_dir.mkdir(parents=True)
    venv.EnvBuilder(with_pip=True).create(solution_venv_dir)


def _get_virtual_environment_executable_path(venv_dir: Path, executable_name: str) -> Path:
    if platform.system() == "Windows":
        venv_dir_exec = venv_dir / "Scripts" / f"{executable_name}.exe"
    elif platform.system() == "Linux":
        venv_dir_exec = venv_dir / "bin" / f"{executable_name}"
    else:
        raise ValueError("Unsupported operating system")
    return venv_dir_exec


def _get_poetry_link_command(poetry_env_poetry_exec: Path, solution_env_poetry_exec: Path):
    if platform.system() == "Windows":
        cmd = [
            "powershell",
            "-Command",
            "New-Item",
            "-ItemType",
            "HardLink",
            "-Path",
            solution_env_poetry_exec.as_posix(),
            "-Target",
            poetry_env_poetry_exec.as_posix(),
        ]
    elif platform.system() == "Linux":
        cmd = [
            "ln",
            poetry_env_poetry_exec.as_posix(),
            solution_env_poetry_exec.as_posix(),
        ]
    else:
        raise ValueError("Unsupported operating system")
    return cmd


class SetupSolution(Protocol):
    def __call__(self, solution_root_dir: Path) -> tuple[Path, str, str, str]: ...


def _is_poetry_solution(solution_root_dir: Path) -> bool:
    return detect_solution_backend(solution_root_dir) is SolutionBackend.POETRY


def _copy_installer_next_to_solution(solution_root_dir: Path) -> Path:
    # we copy the installer code to a new folder on the same mount as the solution
    # otherwise adding it as a path dependency fails
    installer_src_dir = Path(__file__).parent.parent.parent
    installer_lib_dest_dir = solution_root_dir.parent / "saf-desktop-installer"
    installer_lib_dest_dir.mkdir()
    shutil.copytree(
        installer_src_dir,
        installer_lib_dest_dir,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(
            "doc",
            ".poetry",
            ".github",
            ".ruff_cache",
            ".venv",
            "tests",
            "*.pyc",
            "__pycache__",
        ),
    )
    return installer_lib_dest_dir


def _setup_poetry_solution(solution_root_dir: Path, solution_env: dict[str, str]) -> Path:
    solution_pyproject_data = load_toml(solution_root_dir / "pyproject.toml")

    solution_venv_dir = solution_root_dir / ".venv"
    _create_virtual_environment(solution_venv_dir)
    assert solution_venv_dir.is_dir()
    solution_env["VIRTUAL_ENV"] = solution_venv_dir.as_posix()  # for poetry to install dependencies in the right venv

    poetry_venv_dir = solution_root_dir / ".poetry" / ".venv"
    _create_virtual_environment(poetry_venv_dir)
    assert poetry_venv_dir.is_dir()

    poetry_venv_pip_exec = _get_virtual_environment_executable_path(poetry_venv_dir, "pip")
    poetry_version: str = solution_pyproject_data["build-system-requirements"]["build-system-version"]
    cmd = [poetry_venv_pip_exec, "install", f"poetry=={poetry_version}"]
    subprocess.run(cmd)
    # Install poetry-plugin-export if poetry >= 2.0.0 as it is not longer included by default.
    if poetry_version.startswith("2."):
        cmd = [poetry_venv_pip_exec, "install", "poetry-plugin-export>=1.8"]
        subprocess.run(cmd)

    # virtualenv 20.31.0 incompatible with poetry < 2
    if poetry_version.startswith("1."):
        subprocess.run([poetry_venv_pip_exec, "install", "virtualenv==20.30.0"])

    # It is necessary to create the poetry.exe file in the solution environment because it is called
    # in _package/solution.py
    poetry_venv_poetry_exec = _get_virtual_environment_executable_path(poetry_venv_dir, "poetry")
    assert poetry_venv_poetry_exec.is_file()
    solution_venv_poetry_exec = _get_virtual_environment_executable_path(solution_venv_dir, "poetry")
    assert not solution_venv_poetry_exec.is_file()
    cmd = _get_poetry_link_command(poetry_venv_poetry_exec, solution_venv_poetry_exec)
    subprocess.run(cmd)
    assert solution_venv_poetry_exec.is_file()

    installer_lib_dest_dir = _copy_installer_next_to_solution(solution_root_dir)

    # add private packages to the solution
    for staged_whl_file, group_to_add in _stage_extra_packages(
        solution_root_dir,
        SOLUTION_EXTRA_PACKAGES[solution_root_dir.name],
    ):
        cmd = [solution_venv_poetry_exec, "add", "--group", group_to_add, staged_whl_file.as_posix()]
        subprocess.run(cmd, cwd=solution_root_dir, env=solution_env, check=True)

    # create a dependency on the src installer in the build group via poetry add
    if solution_root_dir.name == "my-solution-dash-old":
        cmd = [solution_venv_poetry_exec, "add", "--group", "desktop", installer_lib_dest_dir.as_posix()]
        subprocess.run(cmd, cwd=solution_root_dir, env=solution_env, check=True)
    cmd = [solution_venv_poetry_exec, "add", "--group", "build", installer_lib_dest_dir.as_posix()]
    subprocess.run(cmd, cwd=solution_root_dir, env=solution_env, check=True)

    # install the solution dependencies
    cmd = [solution_venv_poetry_exec, "install", "--all-groups"]
    subprocess.run(cmd, cwd=solution_root_dir, env=solution_env, check=True)

    return _get_virtual_environment_executable_path(solution_venv_dir, "python")


def _setup_uv_solution(solution_root_dir: Path, solution_env: dict[str, str]) -> Path:
    # The solution venv is the project's .venv, as created by saf install.
    solution_env.pop("VIRTUAL_ENV", None)
    installer_lib_dest_dir = _copy_installer_next_to_solution(solution_root_dir)

    # add private packages to the solution
    for staged_whl_file, group_to_add in _stage_extra_packages(
        solution_root_dir,
        SOLUTION_EXTRA_PACKAGES[solution_root_dir.name],
    ):
        cmd = ["uv", "add", "--no-sync", "--group", group_to_add, staged_whl_file.as_posix()]
        subprocess.run(cmd, cwd=solution_root_dir, env=solution_env, check=True)

    # create a dependency on the src installer in the build group
    cmd = ["uv", "add", "--no-sync", "--group", "build", installer_lib_dest_dir.as_posix()]
    subprocess.run(cmd, cwd=solution_root_dir, env=solution_env, check=True)

    # install the solution dependencies
    cmd = ["uv", "sync", "--all-groups", "--python", sys.executable]
    subprocess.run(cmd, cwd=solution_root_dir, env=solution_env, check=True)

    return _get_virtual_environment_executable_path(solution_root_dir / ".venv", "python")


def _setup_solution(solution_root_dir: Path) -> tuple[Path, str, str, str]:
    # setup a working venv for the solution like what saf install would do in a real setup.
    solution_env = os.environ.copy()
    _load_filtered_dotenv(solution_root_dir / ".env", solution_env)

    if _is_poetry_solution(solution_root_dir):
        solution_venv_python_exec = _setup_poetry_solution(solution_root_dir, solution_env)
    else:
        solution_venv_python_exec = _setup_uv_solution(solution_root_dir, solution_env)

    env_path = solution_root_dir / ".env"
    # Replace APPDATA_PLACEHOLDER in the solution's .env file with the appropriate value according to the OS.
    appdata_directory = get_appdata_directory()
    env_content = env_path.read_text() if env_path.is_file() else ""
    env_path.write_text(env_content.replace("APPDATA_PLACEHOLDER", appdata_directory))
    glow_api_port = str(get_random_free_port())
    glow_ui_port = str(get_random_free_port())
    portal_ui_port = str(get_random_free_port())
    set_key(env_path, "GLOW_API_PORT", glow_api_port)
    set_key(env_path, "GLOW_UI_PORT", glow_ui_port)
    set_key(env_path, "PORTAL_UI_PORT", portal_ui_port)

    assert solution_venv_python_exec.is_file()

    return solution_venv_python_exec, glow_api_port, glow_ui_port, portal_ui_port


@pytest.fixture
def setup_solution() -> SetupSolution:
    """Fixture to set up a solution in a temporary directory."""
    return _setup_solution


@pytest.fixture(scope="session")
def session_solution_factory(
    tmp_path_factory: pytest.TempPathFactory,
    solution_backend: SolutionBackend,
) -> Callable[[str], tuple[Path, Path, str, str, str]]:
    """Factory to create session solutions with different parameters."""

    def _get_or_create_solution(solution_name: str = "my-solution-dash") -> tuple[Path, Path, str, str, str]:
        cache_key = (solution_backend, solution_name)
        if cache_key in _session_solutions_cache:
            logger.info(f"Using cached session solution: {solution_name}")
            return _session_solutions_cache[cache_key]

        logger.info(f"Creating new session solution: {solution_name}")

        # Create a session-level temp directory
        session_tmp = tmp_path_factory.mktemp(f"session_solution_{solution_backend.value}_{solution_name}")

        # Copy the solution template to session directory
        test_assets_dir = Path(__file__).parent.parent / "mocks"
        template_dir = test_assets_dir / solution_name

        if not template_dir.exists():
            raise ValueError(f"Solution template not found: {template_dir}")

        solution_root_dir = session_tmp / solution_name
        copy_mock_solution(template_dir, solution_root_dir, solution_backend)

        # Use the extracted _setup_solution function directly
        solution_venv_python_exec, glow_api_port, glow_ui_port, portal_ui_port = _setup_solution(solution_root_dir)

        result = (solution_root_dir, solution_venv_python_exec, glow_api_port, glow_ui_port, portal_ui_port)
        _session_solutions_cache[cache_key] = result
        logger.info(f"Cached session solution: {solution_name}")
        return result

    return _get_or_create_solution


@pytest.fixture(scope="session")
def session_solution_setup(
    session_solution_factory: Callable[[str], tuple[Path, Path, str, str, str]],
) -> tuple[Path, Path, str, str, str]:
    """Default session solution setup for my-solution-dash."""
    return session_solution_factory("my-solution-dash")


def _stage_extra_packages(
    solution_root_dir: Path,
    packages_to_add: dict[str, str],
) -> list[tuple[Path, str]]:
    """Copy extra wheel files into the solution directory and return them with their dependency group."""
    extra_packages_dir = os.getenv("SAF_EXTRA_PACKAGES_DIR", None)
    if not extra_packages_dir:
        return []

    staged_dir = solution_root_dir / ".saf-extra-packages"
    staged_dir.mkdir(exist_ok=True)

    staged_packages: list[tuple[Path, str]] = []
    for whl_file in Path(extra_packages_dir).resolve().glob("*.whl"):
        for package_name, group_to_add in packages_to_add.items():
            if not whl_file.name.startswith(package_name):
                continue
            staged_whl_file = staged_dir / whl_file.name
            shutil.copy2(whl_file, staged_whl_file)
            staged_packages.append((staged_whl_file, group_to_add))
    return staged_packages


################################################### SOLUTION BUILD ####################################################


def _get_solution_module_name(solution_root_dir: Path) -> str:
    _, solution_module_name = get_solution_namespace_info(solution_root_dir)
    return solution_module_name


def _get_built_solution_embeddable_python_executable(
    solution_root_dir: Path,
    force_python_from_source: bool,
) -> Path | None:
    python_dir = solution_root_dir / "dist" / "solution" / "third_party" / "python"
    if platform.system() == "Windows":
        if force_python_from_source:
            python_file_path = python_dir / "python.exe"
        else:
            python_file_path = next(python_dir.glob("**/python.exe"), None)
    elif platform.system() == "Linux":
        python_file_path = python_dir / "bin" / "python3"
    else:
        raise ValueError("Unsupported operating system")
    return python_file_path


def _get_expected_build_packages(build_packages_directory: Path, solution_root_dir: Path) -> list[Path]:
    pyproject_content = load_toml(solution_root_dir / build_packages_directory / "pyproject.toml")
    expected_build_packages: list[Path] = []
    if "poetry" in pyproject_content.get("tool", {}) and "project" not in pyproject_content:
        dependencies = pyproject_content["tool"]["poetry"]["dependencies"]
        for dep in dependencies:
            if (
                dep not in ["python", "ansys-saf-desktop-installer"]
                and isinstance(dependencies[dep], dict)
                and "path" in dependencies[dep]
            ):
                expected_build_packages.append(build_packages_directory / dependencies[dep]["path"])
        return expected_build_packages

    for sources in pyproject_content.get("tool", {}).get("uv", {}).get("sources", {}).values():
        for source in sources if isinstance(sources, list) else [sources]:
            path = source.get("path", "")
            if path.endswith(".whl") and (source.get("marker") is None or Marker(source["marker"]).evaluate()):
                expected_build_packages.append(build_packages_directory / path)
    return expected_build_packages


def _get_common_built_solution_files(
    solution_module_name: str,
    solution_package_name: str,
    solution_root_dir: Path,
) -> list[Path]:
    dist_dir = Path("dist")
    definitions_dir = dist_dir / "solution" / "definitions" / solution_module_name
    shortcut_suffix = ".ico" if platform.system() == "Windows" else ".png"
    expected_solution_files = [
        dist_dir / f"{solution_package_name}-0.1.dev0-py3-none-any.whl",
        dist_dir / f"{solution_package_name}-0.1.dev0.tar.gz",
        dist_dir / "solution" / "solution-metadata.json",
        dist_dir / "solution" / "solution_desktop_deployment.py",
        dist_dir / "solution" / "version.txt",
        dist_dir / "solution" / "assets" / "favicon.ico",
        dist_dir / "solution" / "assets" / "favicon.png",
        dist_dir / "solution" / "assets" / f"shortcut{shortcut_suffix}",
        dist_dir / "solution" / "assets" / "installer_ui_logo.png",
        definitions_dir / ".env",
        definitions_dir / "pyproject.toml",
        definitions_dir / "tools" / "pip_requirements.txt",
    ]
    if _is_poetry_solution(solution_root_dir):
        expected_solution_files += [
            definitions_dir / "poetry.lock",
            definitions_dir / "tools" / "poetry_requirements.txt",
        ]
    else:
        expected_solution_files += [
            definitions_dir / "uv.lock",
            definitions_dir / "uv-groups.txt",
            definitions_dir / "uv-requirements.txt",
            definitions_dir / "tools" / ("uv.exe" if platform.system() == "Windows" else "uv"),
        ]
    expected_build_packages = _get_expected_build_packages(definitions_dir, solution_root_dir)
    return expected_solution_files + expected_build_packages


def _get_solution_installer_path(solution_root_dir: Path) -> Path:
    dist_dir = solution_root_dir / "dist"
    if platform.system() == "Windows":
        installer_files = sorted(dist_dir.glob("*-installer.exe"))
    elif platform.system() == "Linux":
        installer_files = sorted(path for path in dist_dir.glob("*-installer") if path.is_file())
    else:
        raise ValueError("Unsupported operating system")

    if installer_files:
        return installer_files[0]

    installer_path = dist_dir / f"{solution_root_dir.name}-installer"
    installer_path = installer_path / installer_path.name if installer_path.is_dir() else installer_path
    return installer_path.with_suffix(".exe") if platform.system() == "Windows" else installer_path


def check_built_solution_files(
    solution_root_dir: Path,
    with_installer: bool = True,
    with_pyproject: bool = True,
    with_python: bool = True,
    offline_package: bool = False,
    with_documentation: bool = True,
    with_method_assets: bool = True,
    with_encrypted_assets: bool = False,
    python_version: str | None = None,
    force_python_from_source: bool = False,
    executable_as_dir: bool = False,
    expected_non_ansys_wheels: int | None = None,
):
    solution_module_name = _get_solution_module_name(solution_root_dir)

    solution_package_name = SolutionInfo(solution_root_dir).solution_package_name.replace("-", "_")

    assert all(
        (solution_root_dir / path).is_file()
        for path in _get_common_built_solution_files(
            solution_module_name,
            solution_package_name,
            solution_root_dir,
        )
    )

    solution_wheel = solution_root_dir / "dist" / f"{solution_package_name}-0.1.dev0-py3-none-any.whl"
    with zipfile.ZipFile(solution_wheel) as wheel_zip:
        files_in_wheel = wheel_zip.namelist()
        namespace_root_parts, _module = get_solution_namespace_info(solution_root_dir)
        namespace_prefix = "/".join(namespace_root_parts)
        asset_file = f"{namespace_prefix}/{solution_module_name}/method_assets/factor.txt"
        doctrees_folder = f"{namespace_prefix}/{solution_module_name}/html-doc/.doctrees/"
        index_doc_file = f"{namespace_prefix}/{solution_module_name}/html-doc/index.html"
        if with_documentation:
            assert index_doc_file in files_in_wheel
            assert "My mock documentation." in wheel_zip.read(index_doc_file).decode("utf-8")
            assert not any(file_name.startswith(doctrees_folder.rstrip("/")) for file_name in files_in_wheel)
        else:
            assert all(
                not file_name.startswith(f"{namespace_prefix}/{solution_module_name}/html-doc")
                for file_name in files_in_wheel
            )
        if with_encrypted_assets:
            assert f"{asset_file}.encrypted" in files_in_wheel
            assert asset_file not in files_in_wheel
        elif with_method_assets:
            assert f"{asset_file}.encrypted" not in files_in_wheel
            assert asset_file in files_in_wheel
        else:
            assert f"{asset_file}.encrypted" not in files_in_wheel
            assert asset_file not in files_in_wheel

    if with_pyproject:
        assert (
            solution_root_dir / "dist" / "solution" / "definitions" / solution_module_name / "pyproject.toml"
        ).is_file()

    definitions_dir = solution_root_dir / "dist" / "solution" / "definitions" / solution_module_name
    assert (definitions_dir / f"{solution_package_name}-0.1.dev0-py3-none-any.whl").is_file()
    # Poetry stages dependency wheels next to the solution wheel; UV stages them in a wheelhouse folder.
    wheels_dir = definitions_dir if _is_poetry_solution(solution_root_dir) else definitions_dir / "wheelhouse"
    staged_wheels = list(wheels_dir.glob("*.whl"))
    staged_ansys_wheels = list(wheels_dir.glob("ansys_*.whl"))
    assert staged_ansys_wheels
    if offline_package:
        assert any(f.name.startswith("aiofiles-") for f in staged_wheels)
        assert len(staged_wheels) > len(staged_ansys_wheels) + 10
    else:
        if expected_non_ansys_wheels is None:
            # The default mock stages custom-package-for-test-2 and, for UV, scooby from a direct wheel URL.
            expected_non_ansys_wheels = 1 if _is_poetry_solution(solution_root_dir) else 2
        assert len(staged_wheels) == len(staged_ansys_wheels) + expected_non_ansys_wheels

    installer_path = _get_solution_installer_path(solution_root_dir)
    assert installer_path.is_file() if with_installer else not installer_path.exists()
    if executable_as_dir:
        assert (installer_path.parent / "_internal").is_dir()

    current_python_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    python_version = python_version or current_python_version
    embeddable_python_exec = _get_built_solution_embeddable_python_executable(
        solution_root_dir,
        force_python_from_source,
    )
    if with_python:
        assert embeddable_python_exec
        assert embeddable_python_exec.is_file()
        major_minor_key: tuple[int, int] = parse_version(python_version).release[:2]  # pyright: ignore[reportAssignmentType]
        output = subprocess.check_output([embeddable_python_exec, "--version"], text=True).strip()
        parsed_python_version = parse_version(output.split(" ")[-1])
        minimum_python_version = MINIMUM_REQUIRED_VERSIONS[major_minor_key]
        assert parsed_python_version >= minimum_python_version
    else:
        assert embeddable_python_exec is None or not embeddable_python_exec.is_file()

    # Check no virtual environment was left inside dist/ after preparing the packaged lock file
    assert not (solution_root_dir / "dist" / "solution" / "definitions" / solution_module_name / ".venv").is_dir()


def check_dependencies_can_be_upgraded(solution_root_dir: Path, solution_venv_python_exec: Path):
    is_poetry_solution = _is_poetry_solution(solution_root_dir)
    lock_path = solution_root_dir / ("poetry.lock" if is_poetry_solution else "uv.lock")
    original_lock_data = load_toml(lock_path)
    shutil.move(lock_path, lock_path.with_suffix(".lock.bak"))

    if is_poetry_solution:
        solution_venv_poetry_exec = solution_venv_python_exec.parent / (
            "poetry.exe" if platform.system() == "Windows" else "poetry"
        )
        subprocess.run([solution_venv_poetry_exec, "lock"], cwd=solution_root_dir)
    else:
        subprocess.run(["uv", "lock"], cwd=solution_root_dir)

    new_lock_data = load_toml(lock_path)

    original_packages = {
        package["name"]: package["version"] for package in original_lock_data["package"] if "version" in package
    }
    assert any(
        parse_version(new_package["version"]) > parse_version(original_version)
        for new_package in new_lock_data["package"]
        if "version" in new_package and (original_version := original_packages.get(new_package["name"]))
    )

    shutil.move(lock_path.with_suffix(".lock.bak"), lock_path)


class BuildSolution(Protocol):
    def __call__(
        self,
        args: list[str],
        python_exec: Path,
        solution_root_dir: Path,
        expected_error: str | None = None,
    ) -> list[str]: ...


def _build_solution(
    args: list[str],
    python_exec: Path,
    solution_root_dir: Path,
    expected_error: str | None = None,
) -> list[str]:
    solution_env = os.environ.copy()
    solution_venv_bin_dir = (
        solution_root_dir / ".venv" / "Scripts"
        if platform.system() == "Windows"
        else solution_root_dir / ".venv" / "bin"
    )
    solution_env["VIRTUAL_ENV"] = str(solution_venv_bin_dir.parent)
    solution_env["PATH"] = os.pathsep.join([str(solution_venv_bin_dir), solution_env.get("PATH", "")])
    cmd = [
        python_exec,
        "-m",
        "ansys.saf.desktop.installer",
    ] + args

    def run_installer() -> str:
        return subprocess.check_output(
            cmd,
            env=solution_env,
            cwd=solution_root_dir,
            text=True,
            stderr=subprocess.STDOUT,
        )

    if expected_error:
        with pytest.raises(subprocess.CalledProcessError) as e:
            run_installer()
        assert expected_error in e.value.output
        return []

    try:
        desktop_installer_output = run_installer()
    except subprocess.CalledProcessError as e:
        logger.error("Build solution failed with error:\n%s", e.output)
        raise
    return desktop_installer_output.splitlines()


@pytest.fixture
def build_solution() -> BuildSolution:
    """Fixture to build the solution with different parameters."""
    return _build_solution


@pytest.fixture(scope="session")
def session_built_solution(
    session_solution_setup: tuple[Path, Path, str, str, str],
) -> tuple[Path, Path, str, str, str]:
    """
    Session-scoped fixture that builds the solution once and reuses it across all tests.
    """
    solution_root_dir, solution_venv_python_exec, glow_api_port, glow_ui_port, portal_ui_port = session_solution_setup

    # Use the extracted _build_solution function directly
    logger.info(f"Building session solution: {solution_root_dir.name}")
    _build_solution([], solution_venv_python_exec, solution_root_dir)
    check_built_solution_files(solution_root_dir)
    logger.info(f"Session solution built successfully: {solution_root_dir.name}")

    return solution_root_dir, solution_venv_python_exec, glow_api_port, glow_ui_port, portal_ui_port


################################################## SOLUTION INSTALL ###################################################


def assert_webview2_is_checked(install_output: list[str]):
    """Assert the check for WebView2 is in the installation output log."""
    if platform.system() == "Windows":
        assert find_msg_in_output("- Microsoft Edge WebView2 Runtime: ", install_output)
    else:
        assert not find_msg_in_output("WebView2", install_output)


def assert_long_paths_are_checked(install_output: list[str]):
    """Assert the check for long paths is in the installation output log."""
    if platform.system() == "Windows":
        assert find_msg_in_output("- Windows Long Path enabled: ", install_output)
    else:
        assert not find_msg_in_output("Long paths", install_output)


def _get_installed_solution_root_dir_name(solution_root_dir: Path) -> str:
    return f"{SOLUTION_DISPLAY_NAME[solution_root_dir.name]} Solution"


def _get_installed_solution_version_dir(installation_path: Path, solution_root_dir: Path) -> Path:
    installed_solution_root_dir_name = _get_installed_solution_root_dir_name(solution_root_dir)
    installed_solution_version_dir = installation_path / installed_solution_root_dir_name / "0.1.dev0"
    return installed_solution_version_dir


def _get_installed_solution_venv_python_executable(installation_path: Path, solution_root_dir: Path) -> Path:
    installed_solution_version_dir = _get_installed_solution_version_dir(installation_path, solution_root_dir)
    solution_module_name = _get_solution_module_name(solution_root_dir)
    installed_solution_venv_dir = installed_solution_version_dir / "definitions" / solution_module_name / ".venv"
    if platform.system() == "Windows":
        return installed_solution_venv_dir / "Scripts" / "python.exe"
    elif platform.system() == "Linux":
        return installed_solution_venv_dir / "bin" / "python"
    else:
        raise ValueError("Unsupported operating system")


def _get_installed_solution_venv_packages_dir(
    installation_path: Path,
    solution_root_dir: Path,
    python_version: str | None = None,
) -> Path:
    installed_solution_version_dir = _get_installed_solution_version_dir(installation_path, solution_root_dir)
    solution_module_name = _get_solution_module_name(solution_root_dir)
    python_version = (
        ".".join(python_version.split(".")[:2])
        if python_version
        else f"{sys.version_info.major}.{sys.version_info.minor}"
    )
    installed_solution_venv_packages_dir = (
        installed_solution_version_dir
        / "definitions"
        / solution_module_name
        / ".venv"
        / ("Lib" if platform.system() == "Windows" else "lib")
        / ("site-packages" if platform.system() == "Windows" else f"python{python_version}/site-packages")
    )
    return installed_solution_venv_packages_dir


def _get_installed_solution_package_dir(installed_solution_venv_packages_dir: Path, solution_root_dir: Path) -> Path:
    solution_module_name = _get_solution_module_name(solution_root_dir)
    installed_solution_package_dir = installed_solution_venv_packages_dir / "ansys" / "solutions" / solution_module_name
    return installed_solution_package_dir


def check_solution_module_preload_is_executed(
    tmp_path: Path,
    solution_root_dir: Path,
    with_obfuscation: bool = False,
    python_version: str | None = None,
    use_sudo: bool = False,
) -> None:
    installation_path = tmp_path if not use_sudo else Path("/opt") / "ansys_inc" / TARGET_SOLUTIONS_DIRECTORY_NAME
    installed_solution_venv_python_exec = _get_installed_solution_venv_python_executable(
        installation_path,
        solution_root_dir,
    )
    output = subprocess.check_output(
        [installed_solution_venv_python_exec.absolute().as_posix(), "-c", "import sys; print(sys.path)"],
        text=True,
    ).strip()
    sys_paths: list[Path] = [Path(sys_path) for sys_path in ast.literal_eval(output)]
    installed_solution_venv_packages_dir = _get_installed_solution_venv_packages_dir(
        installation_path,
        solution_root_dir,
        python_version,
    )
    assert installed_solution_venv_packages_dir in sys_paths
    if not with_obfuscation:
        installed_solution_package_dir = _get_installed_solution_package_dir(
            installed_solution_venv_packages_dir,
            solution_root_dir,
        )
        assert (installed_solution_package_dir / "__pycache__").is_dir()
        assert (installed_solution_package_dir / "solution" / "__pycache__").is_dir()
        assert (installed_solution_package_dir / "ui" / "__pycache__").is_dir()


def _get_embedded_python_executable(
    tmp_path: Path,
    solution_root_dir: Path,
    force_python_from_source: bool,
) -> Path:
    installed_solution_version_dir = _get_installed_solution_version_dir(tmp_path, solution_root_dir)
    python_dir = installed_solution_version_dir / "python"
    if platform.system() == "Windows":
        if force_python_from_source:
            return python_dir / "python.exe"
        return next(python_dir.glob("**/python.exe"))
    elif platform.system() == "Linux":
        return python_dir / "bin" / "python3"
    else:
        raise ValueError("Unsupported operating system")


def _check_solution_environment_uses_downloaded_python(
    tmp_path: Path,
    solution_root_dir: Path,
    force_python_from_source: bool,
) -> None:
    embedded_python_exec = _get_embedded_python_executable(tmp_path, solution_root_dir, force_python_from_source)
    assert embedded_python_exec.is_file()
    installed_solution_venv_python_exec = _get_installed_solution_venv_python_executable(tmp_path, solution_root_dir)
    assert installed_solution_venv_python_exec.is_file()
    cmd = [installed_solution_venv_python_exec, "-c", "import sys; print(sys.base_prefix)"]
    installed_solution_venv_python_base_prefix = Path(subprocess.check_output(cmd, text=True).strip())
    if platform.system() == "Windows":
        if "PCbuild" in str(embedded_python_exec):
            base_prefix_dir = embedded_python_exec.parent.parent.parent
            assert installed_solution_venv_python_base_prefix.as_posix() == base_prefix_dir.as_posix()
        else:
            assert installed_solution_venv_python_base_prefix.as_posix() == embedded_python_exec.parent.as_posix()
    elif platform.system() == "Linux":
        assert installed_solution_venv_python_base_prefix.as_posix() == embedded_python_exec.parent.parent.as_posix()
    else:
        raise ValueError("Unsupported operating system")


def _check_markers(markers: Any, python_version: str) -> bool:
    if not markers:
        return True
    marker_list: list[Marker] = []
    if isinstance(markers, str):
        marker_list.append(Marker(markers))
    else:
        marker_list += [Marker(markers[group]) for group in markers if group in ["main", "desktop", "ui", "doc"]]

    return all(
        marker.evaluate(
            {
                "python_version": ".".join(python_version.split(".")[:2]),
                "python_full_version": python_version,
            },
        )
        for marker in marker_list
    )


def _get_expected_poetry_package_versions(solution_root_dir: Path, python_version: str) -> dict[str, str]:
    poetry_lock_data = load_toml(solution_root_dir / "poetry.lock")
    expected_package_versions: dict[str, str] = {}
    for package in poetry_lock_data["package"]:
        if not any(group in package.get("groups", []) for group in ["main", "desktop", "ui", "doc"]) or package[
            "name"
        ] in ["ansys-saf-desktop-installer", "pyinstaller"]:
            continue
        if _check_markers(package.get("markers", ""), python_version):
            expected_package_versions[package["name"].replace("_", "-").lower()] = package["version"]
    return expected_package_versions


def _get_expected_uv_package_versions(solution_root_dir: Path, python_version: str, tmp_path: Path) -> dict[str, str]:
    pylock_path = tmp_path / "pylock.expected.toml"
    cmd = ["uv", "export", "--frozen", "--format", "pylock.toml", "--no-default-groups", "--no-emit-project"]
    definitions_dir = (
        solution_root_dir / "dist" / "solution" / "definitions" / _get_solution_module_name(solution_root_dir)
    )
    groups = load_toml(definitions_dir / "pyproject.toml").get("dependency-groups", {})
    for group in ("desktop", "ui", "doc"):
        if group in groups:
            cmd += ["--group", group]
    subprocess.run([*cmd, "--output-file", str(pylock_path)], cwd=definitions_dir, check=True, capture_output=True)
    expected_package_versions: dict[str, str] = {}
    for package in load_toml(pylock_path)["packages"]:
        package_name = package["name"].replace("_", "-").lower()
        if package_name in {"ansys-saf-desktop-installer", "pyinstaller"}:
            continue
        if _check_markers(package.get("marker", ""), python_version):
            expected_package_versions[package_name] = package["version"]
    return expected_package_versions


def check_dependencies(
    tmp_path: Path,
    solution_root_dir: Path,
    python_version: str | None = None,
    excluded_dependencies: list[str] | None = None,
    required_dependencies: list[str] | None = None,
    use_sudo: bool = False,
) -> None:
    """
    Check that the specified dependencies are installed or not installed in the solution's virtual environment.

    Args:
        tmp_path: Temporary path where the solution is installed
        solution_root_dir: Root directory of the solution
        python_version: Python version to evaluate markers against (defaults to current Python version if None)
        excluded_dependencies: List of dependencies that must NOT be installed
        required_dependencies: List of dependencies that must be installed
    """
    python_version = python_version or f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"

    if _is_poetry_solution(solution_root_dir):
        expected_package_versions = _get_expected_poetry_package_versions(solution_root_dir, python_version)
    else:
        expected_package_versions = _get_expected_uv_package_versions(solution_root_dir, python_version, tmp_path)

    assert expected_package_versions

    installation_path = tmp_path if not use_sudo else Path("/opt") / "ansys_inc" / TARGET_SOLUTIONS_DIRECTORY_NAME
    installed_solution_venv_python_exec = _get_installed_solution_venv_python_executable(
        installation_path,
        solution_root_dir,
    )
    assert installed_solution_venv_python_exec.is_file()

    cmd = ["uv", "pip", "list", "--python", installed_solution_venv_python_exec, "--format", "json"]
    installed_package_versions = {
        pkg["name"].replace("_", "-").lower(): pkg["version"]
        for pkg in json.loads(subprocess.check_output(cmd, text=True))
    }

    # The installed packages are the expected packages plus the solution itself and, depending on the installer, pip
    installed_package_versions.pop("pip", None)
    assert installed_package_versions.pop(
        SolutionInfo(solution_root_dir).solution_package_name.replace("_", "-").lower()
    )
    assert installed_package_versions == expected_package_versions

    for package in excluded_dependencies or []:
        cmd = ["uv", "pip", "show", "--python", installed_solution_venv_python_exec, package]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            logger.error("Dependency %s should NOT be installed but was found in the solution", package)
            raise ValueError(f"Dependency {package} should NOT be installed but was found in the solution.")

    for package in required_dependencies or []:
        cmd = ["uv", "pip", "show", "--python", installed_solution_venv_python_exec, package]
        try:
            subprocess.check_output(cmd, text=True)
        except subprocess.CalledProcessError as e:
            logger.error("Required dependency %s not found in the installed solution: %s", package, str(e))
            raise ValueError(f"Required dependency {package} not found in the installed solution.") from e


def _read_windows_shortcut(shortcut_path: Path) -> tuple[Path, str]:
    """Return the target path and arguments of a Windows shortcut, as read by the Windows shell."""
    # pylnk3 truncates targets under C:\Users, so use WScript.Shell (path passed via env, no quoting).
    command = (
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:SAF_TEST_LNK_PATH); $s.TargetPath; $s.Arguments"
    )
    output = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-Command", command],
        encoding="utf-8",
        env={**os.environ, "SAF_TEST_LNK_PATH": str(shortcut_path)},
    )
    target_path, _, arguments = output.strip().partition("\n")
    return Path(target_path.strip()), arguments.strip()


def _check_shortcut_uses_correct_python(shortcut_path: Path, tmp_path: Path, solution_root_dir: Path, pythonw: bool):
    installed_solution_venv_python_exec = _get_installed_solution_venv_python_executable(tmp_path, solution_root_dir)
    assert installed_solution_venv_python_exec.is_file()
    if platform.system() == "Windows":
        target_path, _ = _read_windows_shortcut(shortcut_path)
        assert target_path.parent.as_posix() == installed_solution_venv_python_exec.parent.as_posix()
        python_name = target_path.name
        assert python_name == "pythonw.exe" if pythonw else python_name == "python.exe"
    elif platform.system() == "Linux":
        config = configparser.ConfigParser()
        config.read(shortcut_path)
        entry = config["Desktop Entry"]
        cmd = entry.get("Exec", "")
        python_path = Path(shlex.split(cmd)[0])
        assert python_path.as_posix() == installed_solution_venv_python_exec.as_posix()
        # No pythonw for Linux
    else:
        raise ValueError("Unsupported operating system")


def _shortcut_uses_portal(shortcut_path: Path, tmp_path: Path, solution_root_dir: Path) -> bool:
    installed_solution_venv_python_exec = _get_installed_solution_venv_python_executable(tmp_path, solution_root_dir)
    assert installed_solution_venv_python_exec.is_file()
    if platform.system() == "Windows":
        _, arguments = _read_windows_shortcut(shortcut_path)
        return "--portal" in arguments
    elif platform.system() == "Linux":
        config = configparser.ConfigParser()
        config.read(shortcut_path)
        entry = config["Desktop Entry"]
        cmd = entry.get("Exec", "")
        return "--portal" in cmd
    else:
        raise ValueError("Unsupported operating system")


def _run_as_standard_user(cmd: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Run ``cmd`` with a restricted copy of the current token: Administrators deny-only and no privileges."""
    if sys.platform != "win32":
        raise RuntimeError("Running as a standard user is only supported on Windows.")
    from ctypes import wintypes
    import msvcrt

    class SidAndAttributes(ctypes.Structure):
        _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

    class StartupInfo(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("lpReserved", wintypes.LPWSTR),
            ("lpDesktop", wintypes.LPWSTR),
            ("lpTitle", wintypes.LPWSTR),
            ("dwX", wintypes.DWORD),
            ("dwY", wintypes.DWORD),
            ("dwXSize", wintypes.DWORD),
            ("dwYSize", wintypes.DWORD),
            ("dwXCountChars", wintypes.DWORD),
            ("dwYCountChars", wintypes.DWORD),
            ("dwFillAttribute", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("wShowWindow", wintypes.WORD),
            ("cbReserved2", wintypes.WORD),
            ("lpReserved2", ctypes.c_void_p),
            ("hStdInput", wintypes.HANDLE),
            ("hStdOutput", wintypes.HANDLE),
            ("hStdError", wintypes.HANDLE),
        ]

    class ProcessInformation(ctypes.Structure):
        _fields_ = [
            ("hProcess", wintypes.HANDLE),
            ("hThread", wintypes.HANDLE),
            ("dwProcessId", wintypes.DWORD),
            ("dwThreadId", wintypes.DWORD),
        ]

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.CreateRestrictedToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(SidAndAttributes),
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    advapi32.SetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    advapi32.InitializeAcl.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD]
    advapi32.AddAccessAllowedAce.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    advapi32.CreateProcessAsUserW.argtypes = [
        wintypes.HANDLE,
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.BOOL,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(StartupInfo),
        ctypes.POINTER(ProcessInformation),
    ]

    def check(succeeded: int) -> None:
        if not succeeded:
            raise ctypes.WinError(ctypes.get_last_error())

    token, restricted_token = wintypes.HANDLE(), wintypes.HANDLE()
    # TOKEN_ASSIGN_PRIMARY | TOKEN_DUPLICATE | TOKEN_QUERY | TOKEN_ADJUST_DEFAULT
    check(advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x8B, ctypes.byref(token)))
    admin_sid = ctypes.create_string_buffer(SECURITY_MAX_SID_SIZE)
    admin_sid_size = wintypes.DWORD(SECURITY_MAX_SID_SIZE)
    check(advapi32.CreateWellKnownSid(WIN_BUILTIN_ADMINISTRATORS_SID, None, admin_sid, ctypes.byref(admin_sid_size)))
    sid_to_disable = SidAndAttributes(ctypes.addressof(admin_sid), 0)
    try:
        # DISABLE_MAX_PRIVILEGE, with the Administrators SID made deny-only.
        check(
            advapi32.CreateRestrictedToken(
                token, 0x1, 1, ctypes.byref(sid_to_disable), 0, None, 0, None, ctypes.byref(restricted_token)
            )
        )
    finally:
        kernel32.CloseHandle(token)

    try:
        # Otherwise new objects would be owned by the (now deny-only) Administrators group.
        token_user = ctypes.create_string_buffer(ctypes.sizeof(SidAndAttributes) + SECURITY_MAX_SID_SIZE)
        token_user_size = wintypes.DWORD()
        check(
            advapi32.GetTokenInformation(
                restricted_token, 1, token_user, ctypes.sizeof(token_user), ctypes.byref(token_user_size)
            )
        )  # TokenUser
        owner = ctypes.c_void_p(SidAndAttributes.from_buffer(token_user).Sid)
        # TokenOwner
        check(advapi32.SetTokenInformation(restricted_token, 4, ctypes.byref(owner), ctypes.sizeof(owner)))

        # The elevated default DACL only grants Administrators/SYSTEM; grant the user like a real standard token.
        system_sid = ctypes.create_string_buffer(SECURITY_MAX_SID_SIZE)
        system_sid_size = wintypes.DWORD(SECURITY_MAX_SID_SIZE)
        check(advapi32.CreateWellKnownSid(22, None, system_sid, ctypes.byref(system_sid_size)))  # WinLocalSystemSid
        default_dacl = ctypes.create_string_buffer(1024)
        check(advapi32.InitializeAcl(default_dacl, ctypes.sizeof(default_dacl), 2))  # ACL_REVISION
        for sid in (owner, system_sid):
            check(advapi32.AddAccessAllowedAce(default_dacl, 2, 0x10000000, sid))  # GENERIC_ALL
        default_dacl_ptr = ctypes.c_void_p(ctypes.addressof(default_dacl))
        # TokenDefaultDacl
        check(
            advapi32.SetTokenInformation(
                restricted_token, 6, ctypes.byref(default_dacl_ptr), ctypes.sizeof(default_dacl_ptr)
            )
        )

        with (
            tempfile.TemporaryDirectory() as output_dir,
            Path(os.devnull).open("rb") as stdin,
            (Path(output_dir) / "stdout").open("w+b") as stdout,
            (Path(output_dir) / "stderr").open("w+b") as stderr,
        ):
            std_handles = [msvcrt.get_osfhandle(stream.fileno()) for stream in (stdin, stdout, stderr)]
            for handle in std_handles:
                os.set_handle_inheritable(handle, True)
            startup_info = StartupInfo(
                cb=ctypes.sizeof(StartupInfo),
                dwFlags=0x100,  # STARTF_USESTDHANDLES
                hStdInput=std_handles[0],
                hStdOutput=std_handles[1],
                hStdError=std_handles[2],
            )
            process_info = ProcessInformation()
            command_line = ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd))
            environment = ctypes.create_unicode_buffer(
                "".join(f"{key}={value}\0" for key, value in (env or os.environ).items()) + "\0"
            )
            check(
                advapi32.CreateProcessAsUserW(
                    restricted_token,
                    None,
                    command_line,
                    None,
                    None,
                    True,
                    0x400,  # CREATE_UNICODE_ENVIRONMENT; CREATE_NO_WINDOW fails with STATUS_DLL_INIT_FAILED.
                    environment,
                    None,
                    ctypes.byref(startup_info),
                    ctypes.byref(process_info),
                )
            )
            exit_code = wintypes.DWORD()
            try:
                kernel32.WaitForSingleObject(process_info.hProcess, 0xFFFFFFFF)  # INFINITE
                check(kernel32.GetExitCodeProcess(process_info.hProcess, ctypes.byref(exit_code)))
            finally:
                kernel32.CloseHandle(process_info.hProcess)
                kernel32.CloseHandle(process_info.hThread)
            stdout.seek(0)
            stderr.seek(0)
            encoding = locale.getpreferredencoding(False)
            return subprocess.CompletedProcess(
                cmd,
                exit_code.value,
                stdout.read().decode(encoding, errors="replace"),
                stderr.read().decode(encoding, errors="replace"),
            )
    finally:
        kernel32.CloseHandle(restricted_token)


def _get_expected_windows_desktop_directory(as_standard_user: bool = False) -> Path:
    is_admin = (
        "$false" if as_standard_user else "$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)"
    )
    command = (
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
        "$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent(); "
        f"$isAdmin = {is_admin}; "
        "[Environment]::GetFolderPath($(if ($isAdmin) { 'CommonDesktopDirectory' } else { 'Desktop' }), 'DoNotVerify')"
    )
    output = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command", command], encoding="utf-8")
    return Path(output.strip())


def _get_shortcut_path(solution_root_dir: Path, use_sudo: bool = False, as_standard_user: bool = False) -> Path:
    if platform.system() == "Windows":
        shortcut_dir = _get_expected_windows_desktop_directory(as_standard_user)
        shortcut_path = shortcut_dir / f"{SOLUTION_DISPLAY_NAME[solution_root_dir.name]}.lnk"
    elif platform.system() == "Linux":
        shortcut_dir = Path("/usr/share/applications") if use_sudo else Path(os.environ["HOME"]) / "Desktop"
        shortcut_path = shortcut_dir / f"{SOLUTION_DISPLAY_NAME[solution_root_dir.name]}.desktop"
    else:
        raise ValueError("Unsupported operating system")
    return shortcut_path


def _get_solution_linux_application_path(shortcut_path: Path) -> Path:
    return Path("~/.local/share/applications").expanduser() / shortcut_path.name


def check_installed_solution_files(
    tmp_path: Path,
    solution_root_dir: Path,
    with_python: bool = True,
    pythonw: bool = True,
    force_python_from_source: bool = False,
    use_portal: bool = True,
    use_sudo: bool = False,
    as_standard_user: bool = False,
) -> Path:
    installation_path = tmp_path if not use_sudo else Path("/opt") / "ansys_inc" / TARGET_SOLUTIONS_DIRECTORY_NAME
    installed_solution_version_dir = _get_installed_solution_version_dir(installation_path, solution_root_dir)
    asset_image_suffix = ".ico" if platform.system() == "Windows" else ".png"
    assert (installed_solution_version_dir / "assets" / f"shortcut{asset_image_suffix}").is_file()
    assert (installed_solution_version_dir / "version.txt").is_file()
    solution_module_name = _get_solution_module_name(solution_root_dir)
    installed_solution_module_name_dir = installed_solution_version_dir / "definitions" / solution_module_name
    assert (installed_solution_module_name_dir / ".venv").is_dir()
    assert (installed_solution_module_name_dir / ".env").is_file()
    if not _is_poetry_solution(solution_root_dir):
        # The UV project files and bundled tools are only needed during the installation
        packaging_leftovers = (
            "pyproject.toml",
            "uv.lock",
            "uv-requirements.txt",
            "uv-groups.txt",
            "wheelhouse",
            "tools",
        )
        assert not [name for name in packaging_leftovers if (installed_solution_module_name_dir / name).exists()]
    if with_python:
        _check_solution_environment_uses_downloaded_python(
            installation_path,
            solution_root_dir,
            force_python_from_source,
        )
    shortcut_path = _get_shortcut_path(solution_root_dir, use_sudo, as_standard_user)
    assert shortcut_path.is_file()
    if platform.system() == "Linux" and not use_sudo:
        application_path = _get_solution_linux_application_path(shortcut_path)
        assert application_path.is_file()
    _check_shortcut_uses_correct_python(shortcut_path, installation_path, solution_root_dir, pythonw)
    assert _shortcut_uses_portal(shortcut_path, installation_path, solution_root_dir) == use_portal

    return shortcut_path


class InstallSolution(Protocol):
    def __call__(
        self,
        solution_root_dir: Path,
        tmp_path: Path,
        expected_return_code: int = 0,
        extra_flags: list[str] | None = None,
        use_sudo: bool = False,
        as_standard_user: bool = False,
    ) -> list[str]: ...


@pytest.fixture
def install_solution() -> InstallSolution:

    def _install_solution(
        solution_root_dir: Path,
        tmp_path: Path,
        expected_return_code: int = 0,
        extra_flags: list[str] | None = None,
        use_sudo: bool = False,
        as_standard_user: bool = False,
    ) -> list[str]:
        installer_path = _get_solution_installer_path(solution_root_dir)
        cmd = [installer_path.as_posix(), "--no-ui"]
        cmd += ["--installation-directory", tmp_path.as_posix()] if not use_sudo else []
        if extra_flags:
            cmd.extend(extra_flags)
        installation_env = os.environ.copy()
        if use_sudo:
            # Production get_shortcut_path only checks whether SUDO_USER is truthy. When the test
            # itself was launched under sudo we propagate the real value; otherwise we fall back to
            # the current invoking user so the installer subprocess still takes the root branch.
            installation_env["SUDO_USER"] = os.environ.get("SUDO_USER") or getpass.getuser()
        if as_standard_user:
            is_admin_probe = "import ctypes, sys; sys.exit(ctypes.windll.shell32.IsUserAnAdmin())"
            assert _run_as_standard_user([sys.executable, "-c", is_admin_probe]).returncode == 0, (
                "Installer would run elevated."
            )
            # Elevated pytest creates tmp dirs owned by Administrators, which the restricted token cannot use.
            user = f"{os.environ['USERDOMAIN']}\\{getpass.getuser()}"
            subprocess.run(["icacls", tmp_path, "/grant", f"{user}:(OI)(CI)F", "/Q"], check=True)
            # Wheels cached by elevated runs are only readable by Administrators.
            installation_env["PIP_NO_CACHE_DIR"] = "1"
            p = _run_as_standard_user(cmd, installation_env)
        else:
            p = subprocess.run(cmd, capture_output=True, text=True, env=installation_env)
        assert p.returncode == expected_return_code, p.stderr
        return p.stdout.splitlines()

    return _install_solution


class InstallSolutionGUI(Protocol):
    def __call__(
        self,
        solution_root_dir: Path,
        tmp_path: Path,
        use_sudo: bool = False,
    ) -> SolutionInstallerProcess: ...


@pytest.fixture
def install_solution_via_gui() -> YieldFixture[InstallSolutionGUI]:

    procs: list[SolutionInstallerProcess] = []

    def _install_solution(
        solution_root_dir: Path,
        tmp_path: Path,
        use_sudo: bool = False,
    ) -> SolutionInstallerProcess:
        installer_path = _get_solution_installer_path(solution_root_dir)
        cmd = [installer_path.as_posix()]
        cmd += ["--installation-directory", tmp_path.as_posix()] if not use_sudo else []
        p = SolutionInstallerProcess.run(cmd)
        procs.append(p)
        return p

    yield _install_solution

    for proc in procs:
        proc.stop()


def _get_global_poetry_config_path() -> Path | None:
    cmd = ["poetry", "config", "--list", "-vvv"]
    output = subprocess.check_output(cmd, text=True).splitlines()
    poetry_global_config_line = next((line for line in output if "config.toml" in line), None)

    if poetry_global_config_line:
        poetry_global_config_path = Path(poetry_global_config_line.split(" ")[-1])
        return poetry_global_config_path
    return None


@pytest.fixture
def disable_global_poetry_virtualenvs_creation(tmp_path: Path) -> Generator[None, None, None]:
    poetry_global_config_path = _get_global_poetry_config_path()
    poetry_global_config_backup_path: Path | None = None
    if poetry_global_config_path:
        poetry_global_config_backup_path = tmp_path / "config.toml.bak"
        shutil.copy(poetry_global_config_path, poetry_global_config_backup_path)

    cmd = ["poetry", "config", "virtualenvs.create", "false"]
    subprocess.run(cmd)
    poetry_global_config_path = _get_global_poetry_config_path()
    assert poetry_global_config_path
    assert poetry_global_config_path.is_file()
    poetry_global_config = load_toml(poetry_global_config_path)
    assert not poetry_global_config["virtualenvs"]["create"]

    yield

    if poetry_global_config_backup_path and poetry_global_config_backup_path.is_file():
        shutil.move(poetry_global_config_backup_path, poetry_global_config_path)
    elif poetry_global_config_backup_path is None:
        poetry_global_config_path.unlink(missing_ok=True)
    else:
        raise FileNotFoundError(
            "Could not revert the changes in the global poetry configuration. "
            f"Check the current configuration: {poetry_global_config_path}",
        )


################################################## EXECUTE SOLUTION ###################################################


def get_installed_solution_env_file(tmp_path: Path, solution_root_dir: Path) -> Path:
    installed_solution_version_dir = _get_installed_solution_version_dir(tmp_path, solution_root_dir)
    solution_module_name = _get_solution_module_name(solution_root_dir)
    return installed_solution_version_dir / "definitions" / solution_module_name / ".env"


@retry(stop=stop_after_attempt(300), wait=wait_fixed(1))
def _check_service_health(url: str):
    try:
        if not httpx2.get(url).status_code == 200:
            raise TryAgain
    except Exception:
        raise


@retry(stop=stop_after_attempt(300), wait=wait_fixed(1))
def _get_a_project_identifier(glow_api_port: str) -> str | None:
    try:
        new_project_json = httpx2.post(
            f"http://127.0.0.1:{glow_api_port}/projects",
            json={"display_name": "test"},
        ).json()
        if not new_project_json:
            raise TryAgain
    except Exception:
        raise
    project_identifier: str = new_project_json["name"].removeprefix("projects/")
    return project_identifier


@retry(stop=stop_after_attempt(300), wait=wait_fixed(1))
def _check_message_in_logs(solution_proc: SolutionShortcutProcess, message: str, service: str) -> bool:
    try:
        logs = {
            "orchestrator": solution_proc.orchestrator_logs(),
            "api": solution_proc.api_logs(),
            "ui": solution_proc.ui_logs(),
        }[service]
        if not find_msg_in_output(message, logs):
            raise TryAgain
    except Exception:
        raise
    return True


def check_solution_launched_correctly(
    solution_proc: SolutionShortcutProcess,
    glow_api_port: str,
    glow_ui_port: str,
    portal_ui_port: str,
    selenium_webdriver: WebDriver,
    is_otlp_enabled: bool = False,
    projects_dashboard: bool = False,
) -> str:
    # We need services to be healthy before checking logs or trying to use the solution
    if portal_ui_port != "":
        portal_url = f"http://127.0.0.1:{portal_ui_port}"
        _check_service_health(portal_url)

    api_url = f"http://127.0.0.1:{glow_api_port}/docs"
    _check_service_health(api_url)

    project_identifier = _get_a_project_identifier(glow_api_port)

    project_ui_url = f"http://127.0.0.1:{glow_ui_port}/projects/{project_identifier}"
    _check_service_health(project_ui_url)

    # By default, OTEL is disabled and all logging goes to local files
    if not is_otlp_enabled:
        _check_message_in_logs(solution_proc, "INFO - OTEL Dashboard: not launched", "orchestrator")
        _check_message_in_logs(solution_proc, f"Running GLOW API server on http://127.0.0.1:{glow_api_port}", "api")
        _check_message_in_logs(solution_proc, f"Running GLOW UI server on http://127.0.0.1:{glow_ui_port}", "ui")
    else:
        _check_message_in_logs(solution_proc, "INFO - OTEL Dashboard: http://127.0.0.1:", "orchestrator")
        assert not solution_proc.api_logs()
        assert not solution_proc.ui_logs()

    # Solution is operable
    selenium_webdriver.get(project_ui_url)
    wait_for_element_and_click(selenium_webdriver, "//*[contains(text(), 'First Step')]", element_type=By.XPATH)
    wait_for_text(selenium_webdriver, "result", "")
    first_arg = random.randint(0, 100)
    wait_for_element_and_send_text(selenium_webdriver, "first-arg", str(first_arg))
    second_arg = random.randint(0, 100)
    wait_for_element_and_send_text(selenium_webdriver, "second-arg", str(second_arg))
    wait_for_element_and_click(selenium_webdriver, "calculate")
    wait_for_text(selenium_webdriver, "result", str(first_arg + second_arg))

    if projects_dashboard:
        # The orchestrator serves the Projects Dashboard from the solution UI instead of starting SAF Portal.
        # Read orchestrator.log, not stdout: stdout is not captured when the shortcut runs pythonw on Windows.
        projects_dashboard_url = f"http://127.0.0.1:{glow_ui_port}/projects"
        _check_message_in_logs(solution_proc, f"INFO - Projects Dashboard: {projects_dashboard_url}", "orchestrator")
        _check_message_in_logs(solution_proc, "INFO - SAF Portal: not launched", "orchestrator")
        assert not find_msg_in_output("SAF Portal: http://", solution_proc.orchestrator_logs())
        _check_service_health(projects_dashboard_url)
        selenium_webdriver.get(projects_dashboard_url)
        # The dashboard lists the project created above through the GLOW API, proving it reached the API.
        wait_for_partial_text(selenium_webdriver, "projects-dashboard-container", "test")
    elif portal_ui_port != "":
        assert not find_msg_in_output("Projects Dashboard: http://", solution_proc.orchestrator_logs())

    return project_ui_url


class ExecuteSolution(Protocol):
    def __call__(
        self,
        shortcut_path: Path,
        solution_root_dir: Path,
        pythonw: bool = True,
    ) -> SolutionShortcutProcess: ...


@pytest.fixture
def execute_solution() -> YieldFixture[ExecuteSolution]:

    procs: list[SolutionShortcutProcess] = []

    def _execute_solution(
        shortcut_path: Path,
        solution_root_dir: Path,
        pythonw: bool = True,
    ) -> SolutionShortcutProcess:
        p = SolutionShortcutProcess.run(
            SOLUTION_CLASS_NAME[solution_root_dir.name],
            shortcut_path,
            use_pythonw=(pythonw and platform.system() == "Windows"),
        )
        procs.append(p)
        return p

    yield _execute_solution

    for p in procs:
        p.stop()
