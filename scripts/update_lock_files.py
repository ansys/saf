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

# /// script
# requires-python = ">=3.11"
# dependencies = ["packaging>=23.0", "requests>=2.32", "semver>=3.0,<4"]
# ///

"""Batch-update dependency lock files across a repository.

The script recursively searches for Poetry, uv, and npm project directories and
updates specified packages in their lock files. It is useful for propagating
dependency updates across monorepos or multi-project repositories.

Usage
-----
    uv run scripts/update_lock_files.py <packages> [--root-dir <path>] [--one-by-one] [--npm]
    uv run scripts/update_lock_files.py --dependabot [--repository <owner/repo>] [--root-dir <path>] [--npm] \\
        [--created-within-hours <hours>]

Arguments
---------
packages
    Required unless --dependabot is used. Comma-separated package names, for
    example ``ansys-saf-glow,ansys-saf-cli``.
--dependabot
    Retrieve open alerts, then update only affected tracked non-template lock
    files with known patches. Requires GITHUB_TOKEN with permission to read
    Dependabot alerts.
--repository
    Repository to query with --dependabot. Defaults to GITHUB_REPOSITORY or
    ``ansys/saf``.
--created-within-hours
    With --dependabot, include only currently open alerts created within the
    specified positive number of hours. Without this option, include all open
    alerts.
--root-dir
    Root directory to search for lock files. Defaults to the repository root.
    In Dependabot mode, it must be the Git repository root.
--one-by-one
    Update packages individually instead of all at once. Useful when not all
    packages exist in every project.
--npm
    Update npm package-lock.json files instead of Python lock files.
--system-certs
    Pass --system-certs to uv/uvx to use the OS certificate store. This fixes
    ``invalid peer certificate: UnknownIssuer`` errors behind corporate proxies.

Examples
--------
Update one package across all projects::

    uv run scripts/update_lock_files.py requests

Update multiple packages::

    uv run scripts/update_lock_files.py "ansys-saf-glow,ansys-saf-cli,requests"

Update packages individually, continuing when a package is missing::

    uv run scripts/update_lock_files.py "ansys-saf-glow,ansys-saf-cli" --one-by-one

Update npm packages instead of Python packages::

    uv run scripts/update_lock_files.py "lodash,express" --npm

Search from a specific directory::

    uv run scripts/update_lock_files.py requests --root-dir ./packages

Update lock files affected by open Dependabot alerts::

    uv run --script scripts/update_lock_files.py --dependabot
    uv run --script scripts/update_lock_files.py --dependabot --npm
    uv run --script scripts/update_lock_files.py --dependabot --created-within-hours 24

The Python and npm modes independently retrieve alerts before attempting
updates. Each update targets only the lock file named by the alert. Alerts
without a known patch are reported but not updated. --dependabot cannot be
combined with a package list, --one-by-one, or --system-certs.

The reports in ``dist/dependabot-alerts-<ecosystem>.md`` and
``dist/lock-update-<ecosystem>.md`` include failures and whether all recorded
versions meet each suggested patch version. Meeting a patch version alone does
not establish that an alert is resolved; check Dependabot after the PR merges.
The workflow creates separate PRs for Python and npm changes; template lock
files remain in their existing separate job. Scheduled runs consider alerts
created in the preceding 24 hours; manual runs default to all open alerts and
can specify a creation-time window. Previously open alerts older than the
window are not retried by scheduled runs.

Behavior
--------
In Python mode, the script recursively finds poetry.lock and uv.lock files,
runs ``poetry update <packages> --lock`` in Poetry projects, and runs
``uv lock --upgrade-package <package>`` in uv projects. In npm mode, it
recursively finds package-lock.json files and runs ``npm update <packages>``.

Some projects keep both lock files and separate ``pyproject.poetry.toml`` and
``pyproject.uv.toml`` files. Since both tools read only pyproject.toml, the
script temporarily copies the manager-specific file to pyproject.toml while
running that manager, then restores the original file or removes it if none
existed. Directories without a manager-specific file are processed as usual.

When an update fails, the script prints a warning with the error details and
continues to the next lock file. The default all-at-once mode is faster but
fails the entire update for a project if any package is missing. --one-by-one
is slower but permits partial success.

Normal mode generates ``dist/lock_update_report.md`` with summary counts of
updated, unchanged, not-found, and errored packages, plus a per-lock-file
table of package versions before and after each update. For example::

    # Lock File Update Report

    **Generated:** 2026-11-02 14:30:00 UTC
    **Packages:** requests, flask

    ## Summary

    - **Updated:** 3
    - **Unchanged:** 1
    - **Not found:** 2
    - **Errors:** 0

    ## Details

    ### project1/poetry.lock

    | Package | Before | After | Status |
    |---------|--------|-------|--------|
    | requests | 2.28.0 | 2.31.0 | updated |
    | flask | 2.3.0 | 2.3.0 | unchanged |

Discovery excludes .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache,
.ruff_cache, .venv, venv, .nox, .tox, build, dist, node_modules, and the
``{{cookiecutter.__solution_name}}`` template directory.

Requirements are Python 3.11+, uv (https://github.com/astral-sh/uv) for uv
projects and running Poetry via uvx, and npm (https://www.npmjs.com/) for npm
projects. Exit code 0 indicates success, although warnings may have been
printed for individual failures. This script is licensed under Apache-2.0;
see the license header.
"""

import argparse
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib
from typing import Any

EXCLUDED_DIR_NAMES = {
    ".git",
    ".hg",
    ".mypy_cache",
    ".nox",
    ".pytest_cache",
    ".ruff_cache",
    ".svn",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "venv",
    "{{cookiecutter.__solution_name}}",
}


@dataclass
class PackageUpdate:
    """Represents a package version change."""

    package: str
    version_before: str | None
    version_after: str | None
    error: str | None = None

    @property
    def status(self) -> str:
        """Return the status of the update."""
        if self.error:
            return "error"
        if self.version_before is None:
            return "not found"
        if self.version_before == self.version_after:
            return "unchanged"
        return "updated"


@dataclass
class LockFileUpdate:
    """Represents updates to a single lock file."""

    lock_file: Path
    package_updates: list[PackageUpdate] = field(default_factory=list)
    error: str | None = None


@contextmanager
def manager_pyproject(project_dir: Path, manager: str) -> Iterator[None]:
    """Temporarily expose ``pyproject.<manager>.toml`` as ``pyproject.toml``.

    Projects that support both Poetry and uv keep one project file per manager, but both tools only
    read ``pyproject.toml``. The original ``pyproject.toml`` (if any) is restored on exit.
    """
    manager_file = project_dir / f"pyproject.{manager}.toml"
    pyproject = project_dir / "pyproject.toml"
    if not manager_file.is_file():
        yield
        return

    original = pyproject.read_bytes() if pyproject.exists() else None
    pyproject.write_bytes(manager_file.read_bytes())
    try:
        yield
    finally:
        if original is None:
            pyproject.unlink(missing_ok=True)
        else:
            pyproject.write_bytes(original)


def _with_manager_pyproject(
    run: Callable[..., subprocess.CompletedProcess[str]],
    manager: str,
) -> Callable[..., subprocess.CompletedProcess[str]]:
    """Wrap a subprocess runner so it executes with the manager-specific pyproject file in place."""

    def wrapped(command: Sequence[str], *args: object, cwd: Path, **kwargs: object) -> subprocess.CompletedProcess[str]:
        with manager_pyproject(Path(cwd), manager):
            return run(command, *args, cwd=cwd, **kwargs)

    return wrapped


def parse_packages(packages: str) -> list[str]:
    """Parse a comma-separated package list."""
    parsed_packages = [
        package.strip() for package in packages.split(",") if package.strip()
    ]
    if not parsed_packages:
        msg = "At least one package must be provided."
        raise ValueError(msg)

    return parsed_packages


def get_poetry_versions(lock_file: Path, packages: Sequence[str]) -> dict[str, str | None]:
    """Extract package versions from a poetry.lock file."""
    versions: dict[str, str | None] = {pkg: None for pkg in packages}
    if not lock_file.exists():
        return versions

    content = lock_file.read_text(encoding="utf-8")
    # Poetry lock format: [[package]]\nname = "pkg"\nversion = "1.0.0"
    package_pattern = re.compile(
        r'\[\[package\]\]\s*\nname\s*=\s*"([^"]+)"\s*\nversion\s*=\s*"([^"]+)"',
        re.MULTILINE,
    )
    for match in package_pattern.finditer(content):
        name, version = match.groups()
        # Normalize package name (replace - with _ for comparison)
        normalized_name = name.lower().replace("-", "_")
        for pkg in packages:
            if pkg.lower().replace("-", "_") == normalized_name:
                versions[pkg] = version
                break

    return versions


def get_uv_versions(lock_file: Path, packages: Sequence[str]) -> dict[str, str | None]:
    """Extract package versions from a uv.lock file."""
    versions: dict[str, str | None] = {pkg: None for pkg in packages}
    if not lock_file.exists():
        return versions

    content = lock_file.read_text(encoding="utf-8")
    # uv.lock format: [[package]]\nname = "pkg"\nversion = "1.0.0"
    package_pattern = re.compile(
        r'\[\[package\]\]\s*\nname\s*=\s*"([^"]+)"\s*\nversion\s*=\s*"([^"]+)"',
        re.MULTILINE,
    )
    for match in package_pattern.finditer(content):
        name, version = match.groups()
        normalized_name = name.lower().replace("-", "_")
        for pkg in packages:
            if pkg.lower().replace("-", "_") == normalized_name:
                versions[pkg] = version
                break

    return versions


def get_npm_versions(lock_file: Path, packages: Sequence[str]) -> dict[str, str | None]:
    """Extract package versions from a package-lock.json file."""
    versions: dict[str, str | None] = {pkg: None for pkg in packages}
    if not lock_file.exists():
        return versions

    try:
        content = json.loads(lock_file.read_text(encoding="utf-8"))
        # npm v2+ lockfile format
        pkgs = content.get("packages", {})
        for pkg in packages:
            # Check node_modules path
            pkg_path = f"node_modules/{pkg}"
            if pkg_path in pkgs:
                versions[pkg] = pkgs[pkg_path].get("version")
            # Also check dependencies (npm v1 format)
            elif "dependencies" in content and pkg in content["dependencies"]:
                versions[pkg] = content["dependencies"][pkg].get("version")
    except (json.JSONDecodeError, KeyError):
        pass

    return versions


def find_poetry_project_dirs(root_dir: Path) -> list[Path]:
    """Find directories that contain poetry.lock files below a root directory."""
    poetry_lock_files: list[Path] = []

    for current_dir_name, dir_names, file_names in os.walk(root_dir):
        dir_names[:] = [
            dir_name for dir_name in dir_names if dir_name not in EXCLUDED_DIR_NAMES
        ]
        if "poetry.lock" in file_names:
            poetry_lock_files.append(Path(current_dir_name) / "poetry.lock")

    return sorted({poetry_lock_file.parent for poetry_lock_file in poetry_lock_files})


def find_uv_project_dirs(root_dir: Path) -> list[Path]:
    """Find directories that contain uv.lock files below a root directory."""
    uv_lock_files: list[Path] = []

    for current_dir_name, dir_names, file_names in os.walk(root_dir):
        dir_names[:] = [
            dir_name for dir_name in dir_names if dir_name not in EXCLUDED_DIR_NAMES
        ]
        if "uv.lock" in file_names:
            uv_lock_files.append(Path(current_dir_name) / "uv.lock")

    return sorted({uv_lock_file.parent for uv_lock_file in uv_lock_files})


def find_npm_project_dirs(root_dir: Path) -> list[Path]:
    """Find directories that contain package-lock.json files below a root directory."""
    npm_lock_files: list[Path] = []

    for current_dir_name, dir_names, file_names in os.walk(root_dir):
        dir_names[:] = [
            dir_name for dir_name in dir_names if dir_name not in EXCLUDED_DIR_NAMES
        ]
        if "package-lock.json" in file_names:
            npm_lock_files.append(Path(current_dir_name) / "package-lock.json")

    return sorted({npm_lock_file.parent for npm_lock_file in npm_lock_files})


def update_poetry_locks(
    project_dirs: Sequence[Path],
    packages: Sequence[str],
    *,
    one_by_one: bool = False,
    uv_options: Sequence[str] = (),
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> list[LockFileUpdate]:
    """Run Poetry's lock-only package update in each project directory."""
    results: list[LockFileUpdate] = []
    run = _with_manager_pyproject(run, "poetry")
    base_command = ["uvx", *uv_options, "--with", "poetry==2.5.1", "poetry", "update"]

    for project_dir in project_dirs:
        lock_file = project_dir / "poetry.lock"
        print(f"Updating {lock_file}")

        versions_before = get_poetry_versions(lock_file, packages)
        update_result = LockFileUpdate(lock_file=lock_file)

        if one_by_one:
            for package in packages:
                command = [*base_command, package, "--lock"]
                error = None
                try:
                    run(command, cwd=project_dir, check=True, capture_output=True, text=True)
                except subprocess.CalledProcessError as err:
                    error = err.stderr.strip() if err.stderr else "Unknown error"
                    print(f"  Warning: failed to update {package}")
                    if err.stderr:
                        for line in err.stderr.strip().splitlines():
                            print(f"    {line}")

                versions_after = get_poetry_versions(lock_file, [package])
                update_result.package_updates.append(
                    PackageUpdate(
                        package=package,
                        version_before=versions_before[package],
                        version_after=versions_after[package],
                        error=error,
                    )
                )
        else:
            command = [*base_command, *packages, "--lock"]
            error = None
            try:
                run(command, cwd=project_dir, check=True, capture_output=True, text=True)
            except subprocess.CalledProcessError as err:
                error = err.stderr.strip() if err.stderr else "Unknown error"
                print(f"  Warning: failed to update {lock_file}")
                if err.stderr:
                    for line in err.stderr.strip().splitlines():
                        print(f"    {line}")
                update_result.error = error

            versions_after = get_poetry_versions(lock_file, packages)
            for package in packages:
                update_result.package_updates.append(
                    PackageUpdate(
                        package=package,
                        version_before=versions_before[package],
                        version_after=versions_after[package],
                        error=error if error else None,
                    )
                )

        results.append(update_result)

    return results


def update_uv_locks(
    project_dirs: Sequence[Path],
    packages: Sequence[str],
    *,
    one_by_one: bool = False,
    uv_options: Sequence[str] = (),
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> list[LockFileUpdate]:
    """Run uv's lock-only package update in each project directory."""
    results: list[LockFileUpdate] = []
    run = _with_manager_pyproject(run, "uv")

    for project_dir in project_dirs:
        lock_file = project_dir / "uv.lock"
        print(f"Updating {lock_file}")

        versions_before = get_uv_versions(lock_file, packages)
        update_result = LockFileUpdate(lock_file=lock_file)

        if one_by_one:
            for package in packages:
                command = ["uv", "lock", *uv_options, "--upgrade-package", package]
                error = None
                try:
                    run(command, cwd=project_dir, check=True, capture_output=True, text=True)
                except subprocess.CalledProcessError as err:
                    error = err.stderr.strip() if err.stderr else "Unknown error"
                    print(f"  Warning: failed to update {package}")
                    if err.stderr:
                        for line in err.stderr.strip().splitlines():
                            print(f"    {line}")

                versions_after = get_uv_versions(lock_file, [package])
                update_result.package_updates.append(
                    PackageUpdate(
                        package=package,
                        version_before=versions_before[package],
                        version_after=versions_after[package],
                        error=error,
                    )
                )
        else:
            command = ["uv", "lock", *uv_options]
            for package in packages:
                command += ["--upgrade-package", package]
            error = None
            try:
                run(command, cwd=project_dir, check=True, capture_output=True, text=True)
            except subprocess.CalledProcessError as err:
                error = err.stderr.strip() if err.stderr else "Unknown error"
                print(f"  Warning: failed to update {lock_file}")
                if err.stderr:
                    for line in err.stderr.strip().splitlines():
                        print(f"    {line}")
                update_result.error = error

            versions_after = get_uv_versions(lock_file, packages)
            for package in packages:
                update_result.package_updates.append(
                    PackageUpdate(
                        package=package,
                        version_before=versions_before[package],
                        version_after=versions_after[package],
                        error=error if error else None,
                    )
                )

        results.append(update_result)

    return results


def update_npm_locks(
    project_dirs: Sequence[Path],
    packages: Sequence[str],
    *,
    one_by_one: bool = False,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> list[LockFileUpdate]:
    """Run npm update for packages in each project directory."""
    results: list[LockFileUpdate] = []

    for project_dir in project_dirs:
        lock_file = project_dir / "package-lock.json"
        print(f"Updating {lock_file}")

        versions_before = get_npm_versions(lock_file, packages)
        update_result = LockFileUpdate(lock_file=lock_file)

        if one_by_one:
            for package in packages:
                command = ["npm", "update", package]
                error = None
                try:
                    run(command, cwd=project_dir, check=True, capture_output=True, text=True, shell=True)
                except subprocess.CalledProcessError as err:
                    error = err.stderr.strip() if err.stderr else "Unknown error"
                    print(f"  Warning: failed to update {package}")
                    if err.stderr:
                        for line in err.stderr.strip().splitlines():
                            print(f"    {line}")

                versions_after = get_npm_versions(lock_file, [package])
                update_result.package_updates.append(
                    PackageUpdate(
                        package=package,
                        version_before=versions_before[package],
                        version_after=versions_after[package],
                        error=error,
                    )
                )
        else:
            command = ["npm", "update", *packages]
            error = None
            try:
                run(command, cwd=project_dir, check=True, capture_output=True, text=True, shell=True)
            except subprocess.CalledProcessError as err:
                error = err.stderr.strip() if err.stderr else "Unknown error"
                print(f"  Warning: failed to update {lock_file}")
                if err.stderr:
                    for line in err.stderr.strip().splitlines():
                        print(f"    {line}")
                update_result.error = error

            versions_after = get_npm_versions(lock_file, packages)
            for package in packages:
                update_result.package_updates.append(
                    PackageUpdate(
                        package=package,
                        version_before=versions_before[package],
                        version_after=versions_after[package],
                        error=error if error else None,
                    )
                )

        results.append(update_result)

    return results


def generate_report(
    results: list[LockFileUpdate],
    packages: Sequence[str],
    root_dir: Path,
) -> str:
    """Generate a markdown report of the update results."""
    lines: list[str] = []
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    lines.append("# Lock File Update Report")
    lines.append("")
    lines.append(f"**Generated:** {timestamp}")
    lines.append(f"**Packages:** {', '.join(packages)}")
    lines.append("")

    # Summary counts
    total_updated = 0
    total_unchanged = 0
    total_not_found = 0
    total_errors = 0

    for result in results:
        for pkg_update in result.package_updates:
            status = pkg_update.status
            if status == "updated":
                total_updated += 1
            elif status == "unchanged":
                total_unchanged += 1
            elif status == "not found":
                total_not_found += 1
            elif status == "error":
                total_errors += 1

    lines.append("## Summary")
    lines.append("")
    lines.append(f"- **Updated:** {total_updated}")
    lines.append(f"- **Unchanged:** {total_unchanged}")
    lines.append(f"- **Not found:** {total_not_found}")
    lines.append(f"- **Errors:** {total_errors}")
    lines.append("")

    lines.append("## Details")
    lines.append("")

    for result in results:
        try:
            relative_path = result.lock_file.relative_to(root_dir)
        except ValueError:
            relative_path = result.lock_file

        lines.append(f"### {relative_path}")
        lines.append("")

        if result.error:
            lines.append(f"**Error:** {result.error}")
            lines.append("")

        lines.append("| Package | Before | After | Status |")
        lines.append("|---------|--------|-------|--------|")

        for pkg_update in result.package_updates:
            before = pkg_update.version_before or "-"
            after = pkg_update.version_after or "-"
            status = pkg_update.status

            # Add emoji for status
            status_display = {
                "updated": "updated",
                "unchanged": "unchanged",
                "not found": "not found",
                "error": "error",
            }.get(status, status)

            lines.append(f"| {pkg_update.package} | {before} | {after} | {status_display} |")

        lines.append("")

    return "\n".join(lines)


LOCK_NAMES = {"python": {"uv.lock", "poetry.lock"}, "npm": {"package-lock.json"}}
ECOSYSTEM = {"python": "PIP", "npm": "NPM"}
PACKAGE_PATTERNS = {
    "python": re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z"),
    "npm": re.compile(r"(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*\Z"),
}


def tracked_locks(root: Path, ecosystem: str) -> set[str]:
    import retrieve_dependabot_alerts as alerts_api

    git = shutil.which("git")
    if git is None:
        raise FileNotFoundError("git is required to identify tracked lock files")
    repository_root = subprocess.run(
        [git, "rev-parse", "--show-toplevel"], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()
    if Path(repository_root).resolve() != root.resolve():
        raise ValueError("--root-dir must be the repository root in Dependabot mode")
    result = subprocess.run([git, "ls-files", "-z"], cwd=root, check=True, capture_output=True)
    paths = (os.fsdecode(path) for path in result.stdout.split(b"\0") if path)
    return {
        path
        for path in paths
        if Path(path).name in LOCK_NAMES[ecosystem]
        and not path.startswith(f"{alerts_api._COOKIECUTTER_LOCK_DIRECTORY}/")
    }


def select_alerts(alerts: list[dict[str, Any]], locks: set[str], ecosystem: str) -> list[dict[str, Any]]:
    import retrieve_dependabot_alerts as alerts_api

    selected = []
    for alert in alerts:
        vulnerability = alert["securityVulnerability"]
        manifest = alerts_api._normalize_path(alert.get("vulnerableManifestPath") or "")
        if vulnerability["package"]["ecosystem"].upper() == ECOSYSTEM[ecosystem] and manifest in locks:
            selected.append(alert)
    return selected


def lock_versions(lock: Path, package: str) -> list[str]:
    if lock.name in {"uv.lock", "poetry.lock"}:
        from packaging.utils import canonicalize_name

        data = tomllib.loads(lock.read_text(encoding="utf-8"))
        name = canonicalize_name(package)
        return [
            item.get("version", "unknown")
            for item in data.get("package", [])
            if canonicalize_name(item["name"]) == name
        ]

    data = json.loads(lock.read_text(encoding="utf-8"))
    if "packages" in data:
        suffix = f"node_modules/{package}"
        return [
            item.get("version", "unknown")
            for path, item in data["packages"].items()
            if path == suffix or path.endswith(f"/{suffix}")
        ]

    def dependencies(items: dict[str, Any]) -> list[str]:
        versions = []
        for name, item in items.items():
            if name == package:
                versions.append(item.get("version", "unknown"))
            versions.extend(dependencies(item.get("dependencies", {})))
        return versions

    return dependencies(data.get("dependencies", {}))


def patched_status(versions: list[str], patch: str, ecosystem: str) -> str:
    from packaging.version import InvalidVersion, Version
    import semver

    if not versions:
        return "not found in lockfile"
    try:
        if ecosystem == "python":
            fixed = all(Version(version) >= Version(patch) for version in versions)
        else:
            fixed = all(semver.Version.parse(version) >= semver.Version.parse(patch) for version in versions)
    except (InvalidVersion, ValueError) as exc:
        return f"unable to compare versions: {exc}"
    return "meets patch version" if fixed else "below patch version"


def update_package(lock: Path, package: str, ecosystem: str) -> str | None:
    if not PACKAGE_PATTERNS[ecosystem].fullmatch(package):
        return "invalid package name"
    if lock.name == "uv.lock":
        result = update_uv_locks([lock.parent], [package], one_by_one=True)
    elif lock.name == "poetry.lock":
        result = update_poetry_locks([lock.parent], [package], one_by_one=True)
    else:
        command = [
            "npm.cmd" if os.name == "nt" else "npm",
            "update",
            "--package-lock-only",
            "--ignore-scripts",
            package,
        ]
        try:
            subprocess.run(command, cwd=lock.parent, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as exc:
            return (exc.stderr or exc.stdout or str(exc)).strip()
        except OSError as exc:
            return str(exc)
        return None
    return result[0].package_updates[0].error


def retrieve(
    root: Path,
    ecosystem: str,
    repository: str,
    output: Path,
    report: Path,
    created_within_hours: int | None = None,
) -> None:
    import retrieve_dependabot_alerts as alerts_api

    token = alerts_api._get_github_token()
    all_alerts = alerts_api._list_alerts(repository, ["OPEN"], alerts_api._headers(token))
    if created_within_hours is not None:
        all_alerts = alerts_api._filter_created_within(all_alerts, created_within_hours)
    selected = select_alerts(all_alerts, tracked_locks(root, ecosystem), ecosystem)
    output.write_text(json.dumps(selected, indent=2), encoding="utf-8")
    filters = f"non-template {ecosystem} lockfiles"
    if created_within_hours is not None:
        filters += f", created within {created_within_hours} hours"
    report.write_text(
        alerts_api._render_markdown(repository, filters, ["OPEN"], selected),
        encoding="utf-8",
    )
    print(f"Found {len(selected)} open alerts for tracked non-template {ecosystem} lockfiles.")


def update(root: Path, ecosystem: str, input_file: Path, report: Path, paths_file: Path) -> None:
    from packaging.utils import canonicalize_name
    import retrieve_dependabot_alerts as alerts_api

    selected = select_alerts(
        json.loads(input_file.read_text(encoding="utf-8")), tracked_locks(root, ecosystem), ecosystem
    )
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for alert in selected:
        vulnerability = alert["securityVulnerability"]
        path = alerts_api._normalize_path(alert["vulnerableManifestPath"])
        package = vulnerability["package"]["name"]
        if ecosystem == "python":
            package = canonicalize_name(package)
        grouped[(path, package)].append(alert)

    attempted_paths = set()
    attempts: dict[tuple[str, str], tuple[list[str], str | None]] = {}
    for (path, package), package_alerts in sorted(grouped.items()):
        patches = [
            alert["securityVulnerability"]["firstPatchedVersion"]["identifier"]
            for alert in package_alerts
            if alert["securityVulnerability"].get("firstPatchedVersion")
            and alert["securityVulnerability"]["firstPatchedVersion"].get("identifier")
        ]
        lock = root / path
        if not patches:
            continue
        attempted_paths.add(path)
        original = None
        try:
            original = lock.read_bytes()
            before = lock_versions(lock, package)
            error = update_package(lock, package, ecosystem)
        except (OSError, ValueError, KeyError) as exc:
            before, error = [], str(exc)
            print(f"::warning::{path}: {package}: {exc}")
        if error and original is not None and (not lock.exists() or lock.read_bytes() != original):
            lock.write_bytes(original)
        attempts[(path, package)] = (before, error)

    lines = render_updates(root, ecosystem, grouped, attempts)
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    paths_file.write_text("".join(f"{path}\n" for path in sorted(attempted_paths)), encoding="utf-8")


def render_updates(
    root: Path,
    ecosystem: str,
    grouped: dict[tuple[str, str], list[dict[str, Any]]],
    attempts: dict[tuple[str, str], tuple[list[str], str | None]],
) -> list[str]:
    lines = ["# Alerted lockfile update results", ""]
    for (path, package), package_alerts in sorted(grouped.items()):
        lines.extend([f"## `{path}` - `{package}`", ""])
        if (path, package) not in attempts:
            lines.extend(["No patched version is available; update skipped.", ""])
            continue
        before, error = attempts[(path, package)]
        try:
            after = lock_versions(root / path, package)
        except (OSError, ValueError, KeyError) as exc:
            after = []
            error = f"{error}; {exc}" if error else str(exc)
        lines.append(f"- Before: {', '.join(before) or 'not found'}")
        lines.append(f"- After: {', '.join(after) or 'not found'}")
        if error:
            lines.append(f"- Update failed: {error}")
            print(f"::warning::{path}: {package}: update failed")
        for alert in package_alerts:
            patched = (alert["securityVulnerability"].get("firstPatchedVersion") or {}).get("identifier")
            status = patched_status(after, patched, ecosystem) if patched else "no patch available"
            lines.append(f"- Alert #{alert['number']} (patch {patched or 'none'}): {status}")
            if patched and status != "meets patch version":
                print(f"::warning::{path}: {package}: {status}")
        lines.append("")

    if not grouped:
        lines.append("No applicable open alerts.")
    return lines


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Update package lock files (poetry.lock, uv.lock, package-lock.json) across a repository.",
    )
    parser.add_argument(
        "packages",
        nargs="?",
        help="Comma-separated package list to update, for example 'ansys-saf-glow,ansys-saf-cli'.",
    )
    parser.add_argument(
        "--dependabot",
        action="store_true",
        help="Retrieve open Dependabot alerts and update only their affected tracked non-template lock files.",
    )
    parser.add_argument(
        "--repository",
        default=os.environ.get("GITHUB_REPOSITORY", "ansys/saf"),
        help="GitHub repository for Dependabot alerts (default: GITHUB_REPOSITORY or ansys/saf).",
    )
    parser.add_argument(
        "--created-within-hours",
        type=int,
        help="With --dependabot, only include alerts created within this positive number of hours.",
    )
    parser.add_argument(
        "--root-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Root directory to search. Defaults to this repository root.",
    )
    parser.add_argument(
        "--one-by-one",
        action="store_true",
        help="Update packages one at a time instead of all at once.",
    )
    parser.add_argument(
        "--npm",
        action="store_true",
        help="Update npm package-lock.json files instead of Python lock files.",
    )
    parser.add_argument(
        "--system-certs",
        action="store_true",
        help="Pass --system-certs to uv/uvx so the operating system's TLS certificate store is used "
        "(needed behind corporate proxies with custom CA certificates).",
    )
    return parser


def _validate_creation_window(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.created_within_hours is not None:
        if not args.dependabot:
            parser.error("--created-within-hours requires --dependabot.")
        if args.created_within_hours <= 0:
            parser.error("--created-within-hours must be a positive number of hours.")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the lock updater command-line interface."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    _validate_creation_window(parser, args)

    if args.dependabot:
        if args.packages or args.one_by_one or args.system_certs:
            parser.error("--dependabot cannot be combined with packages, --one-by-one, or --system-certs.")
        if not re.fullmatch(r"[^/\s]+/[^/\s]+", args.repository):
            parser.error("--repository must be in OWNER/REPOSITORY format.")
        ecosystem = "npm" if args.npm else "python"
        root = args.root_dir.resolve()
        dist = root / "dist"
        dist.mkdir(exist_ok=True)
        alerts_file = dist / f"dependabot-alerts-{ecosystem}.json"
        retrieve(
            root,
            ecosystem,
            args.repository,
            alerts_file,
            dist / f"dependabot-alerts-{ecosystem}.md",
            args.created_within_hours,
        )
        update(
            root,
            ecosystem,
            alerts_file,
            dist / f"lock-update-{ecosystem}.md",
            dist / f"lock-paths-{ecosystem}.txt",
        )
        return 0

    if not args.packages:
        parser.error("packages are required unless --dependabot is specified.")
    try:
        packages = parse_packages(args.packages)
    except ValueError as error:
        parser.error(str(error))

    results: list[LockFileUpdate] = []

    if args.npm:
        npm_project_dirs = find_npm_project_dirs(args.root_dir)
        if not npm_project_dirs:
            print(f"No package-lock.json files found below {args.root_dir}.")
            return 0
        results = update_npm_locks(npm_project_dirs, packages, one_by_one=args.one_by_one)
    else:
        poetry_project_dirs = find_poetry_project_dirs(args.root_dir)
        uv_project_dirs = find_uv_project_dirs(args.root_dir)
        if not poetry_project_dirs and not uv_project_dirs:
            print(f"No poetry.lock or uv.lock files found below {args.root_dir}.")
            return 0
        uv_options = ["--system-certs"] if args.system_certs else []
        results.extend(
            update_poetry_locks(
                poetry_project_dirs, packages, one_by_one=args.one_by_one, uv_options=uv_options
            )
        )
        results.extend(
            update_uv_locks(uv_project_dirs, packages, one_by_one=args.one_by_one, uv_options=uv_options)
        )

    # Generate and write report
    report = generate_report(results, packages, args.root_dir)
    dist_dir = args.root_dir / "dist"
    dist_dir.mkdir(exist_ok=True)
    report_file = dist_dir / "lock_update_report.md"
    report_file.write_text(report, encoding="utf-8")
    print(f"\nReport written to {report_file}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
