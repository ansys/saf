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
# dependencies = []
# ///

"""Build CI/CD job matrices.

Run with ``uv run .github/actions/ci-cd-job-matrices/ci_cd_job_matrices.py``.
"""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tomllib
from typing import NamedTuple

SAF_PACKAGES = [
    "bdm-python-api",
    "bdm-python-shared-volume",
    "dash-super-components",
    "glow-engine",
    "saf-cli",
    "saf-desktop-installer",
    "saf-desktop-orchestrator",
    "saf-iam-oidc",
    "saf-product-configuration",
    "saf-product-manager",
    "saf-projects-dashboard",
    "saf-templates",
    "saf-testing",
]

FLAGSHIP_PRODUCTS = [
    "aedt",
    "fluent",
    "geometry",
    "mapdl",
    "mechanical",
    "optislang",
    "visor",
]

TESTS_DEFINITIONS_DIR = ".github/workflows/tests_groups_definitions"
TESTS_DEFINITIONS_PER_TARGET = {
    "bdm-python-api": ["bdm-python-api"],
    "bdm-python-shared-volume": ["bdm-python-shared-volume"],
    "dash-super-components": ["dash-super-components"],
    "glow-engine": ["glow-engine", "glow-engine-extended"],
    "saf-cli": ["saf-cli", "saf-cli-extended"],
    "saf-desktop-installer": [
        "saf-desktop-installer",
        "saf-desktop-installer-extended",
    ],
    "saf-desktop-orchestrator": ["saf-desktop-orchestrator"],
    "saf-iam-oidc": ["saf-iam-oidc"],
    "saf-product-configuration": ["saf-product-configuration"],
    "saf-product-manager": ["saf-product-manager"],
    "saf-projects-dashboard": ["saf-projects-dashboard"],
    "saf-templates": ["saf-templates"],
    "saf-testing": ["saf-testing"],
    "examples": ["examples"],
}


# Dependency groups of the root ``pyproject.toml`` that can affect a package, mirroring the ``--group``
# arguments of the package's Moon tasks. CI installs every group into the test environment
# (``moon run root:uv-sync -- --all-groups``), but only packages that tests import, or that pytest
# auto-loads as plugins, can change a test result. The other groups (``dev``, ``doc``,
# ``style-desktop-installer``) hold linters and documentation tools, which the code-style and
# documentation jobs check on every pull request.
SHARED_TESTS_GROUP = "tests"
TESTS_GROUP_PER_PACKAGE = {
    "glow-engine": "tests-glow-engine",
    "saf-cli": "tests-saf-cli",
    "saf-desktop-installer": "tests-desktop-installer",
    "saf-desktop-orchestrator": "tests-saf-desktop-orchestrator",
    "saf-product-manager": "tests-saf-product-manager",
}
# Groups that produce part of the built package and therefore affect its build, not only its tests.
BUILD_GROUP_PER_PACKAGE = {"saf-projects-dashboard": "build-saf-projects-dashboard"}

COMMIT_SHA_PATTERN = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


class LockfileImpact(NamedTuple):
    """Workspace packages affected by a ``uv.lock`` change.

    ``runtime`` lists packages whose own dependencies (or build groups) changed, so they need to be
    rebuilt and retested. ``tests`` is a superset that also contains packages whose test groups changed.
    """

    runtime: list[str]
    tests: list[str]


class _Snapshot(NamedTuple):
    """One side of the lockfile comparison."""

    lock: dict
    packages: dict[str, list[dict]]
    other_groups: dict[str, list[dict]]


def _all_packages_impact() -> LockfileImpact:
    return LockfileImpact(list(SAF_PACKAGES), list(SAF_PACKAGES))


def _require_commit_sha(ref: str) -> None:
    if not COMMIT_SHA_PATTERN.fullmatch(ref):
        msg = f"Not a full commit SHA: {ref!r}"
        raise ValueError(msg)


def read_lockfile(ref: str) -> dict | None:
    """Read the root ``uv.lock`` at a commit, or return None if the commit has none."""
    _require_commit_sha(ref)
    listing = subprocess.check_output(["git", "ls-tree", "--name-only", ref, "--", "uv.lock"], text=True)
    if not listing.strip():
        return None
    content = subprocess.check_output(["git", "show", f"{ref}:uv.lock"], text=True, encoding="utf-8")
    return tomllib.loads(content)


def _packages_by_name(lock: dict) -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = {}
    for package in lock.get("package", []):
        result.setdefault(package["name"], []).append(package)
    return result


def _workspace_groups(lock: dict) -> dict[str, list[dict]]:
    root = next((p for p in lock.get("package", []) if p.get("source", {}).get("virtual") == "."), {})
    return root.get("dev-dependencies", {})


def _workspace_members(lock: dict) -> dict[str, dict]:
    """Map each SAF package directory name to its lock entry."""
    members = {}
    for package in lock.get("package", []):
        path = package.get("source", {}).get("editable", "")
        directory = path.removeprefix("packages/")
        if path.startswith("packages/") and directory in SAF_PACKAGES:
            members[directory] = package
    return members


def _global_settings(lock: dict) -> dict:
    """Everything in the lockfile that is not a package entry or the workspace member list."""
    settings = {key: value for key, value in lock.items() if key not in {"package", "manifest"}}
    settings["manifest"] = {key: value for key, value in lock.get("manifest", {}).items() if key != "members"}
    return settings


def _reaches_changed_package(
    roots: list[tuple[str, tuple[str, ...], bool]],
    packages: dict[str, list[dict]],
    changed: set[str],
) -> bool:
    """Traverse dependencies from ``roots`` and report whether a changed package is reachable.

    A root is ``(name, requested extras, include every extra)``. All locked variants of a package and all
    environment markers are followed, because CI tests several environments.
    """
    pending = list(roots)
    seen: set[tuple[str, tuple[str, ...], bool]] = set()
    while pending:
        state = pending.pop()
        if state in seen:
            continue
        seen.add(state)
        name, extras, all_extras = state
        if name in changed:
            return True
        for package in packages.get(name, []):
            dependencies = list(package.get("dependencies", []))
            optional = package.get("optional-dependencies", {})
            for extra in optional if all_extras else extras:
                dependencies.extend(optional.get(extra, []))
            pending.extend((dep["name"], tuple(dep.get("extra", [])), False) for dep in dependencies)
    return False


def _is_affected(
    roots: list[tuple[str, tuple[str, ...], bool]],
    group_names: list[str],
    snapshot: _Snapshot,
    changed: set[str],
) -> bool:
    groups = _workspace_groups(snapshot.lock)
    if any(groups.get(group, []) != snapshot.other_groups.get(group, []) for group in group_names):
        return True
    group_roots = [
        (dep["name"], tuple(dep.get("extra", [])), False) for group in group_names for dep in groups.get(group, [])
    ]
    return _reaches_changed_package([*roots, *group_roots], snapshot.packages, changed)


def _impact_on_snapshot(snapshot: _Snapshot, changed: set[str]) -> LockfileImpact:
    runtime, tests = [], []
    for target, member in _workspace_members(snapshot.lock).items():
        build_groups = [BUILD_GROUP_PER_PACKAGE[target]] if target in BUILD_GROUP_PER_PACKAGE else []
        if _is_affected([(member["name"], (), True)], build_groups, snapshot, changed):
            runtime.append(target)
        test_groups = [
            SHARED_TESTS_GROUP,
            *([TESTS_GROUP_PER_PACKAGE[target]] if target in TESTS_GROUP_PER_PACKAGE else []),
        ]
        if _is_affected([], test_groups, snapshot, changed):
            tests.append(target)
    return LockfileImpact(runtime, tests)


def lockfile_impact(base: dict | None, head: dict | None) -> LockfileImpact:
    """Find the workspace packages affected by the difference between two parsed lockfiles.

    Both lockfiles are analysed, so removed dependencies are noticed as well as added or updated ones.
    A missing lockfile or a change to lockfile-wide settings affects every package.
    """
    if base is None or head is None or _global_settings(base) != _global_settings(head):
        return _all_packages_impact()

    old_packages = _packages_by_name(base)
    new_packages = _packages_by_name(head)
    changed = {
        name for name in old_packages.keys() | new_packages.keys() if old_packages.get(name) != new_packages.get(name)
    }
    on_base = _impact_on_snapshot(_Snapshot(base, old_packages, _workspace_groups(head)), changed)
    on_head = _impact_on_snapshot(_Snapshot(head, new_packages, _workspace_groups(base)), changed)

    runtime = set(on_base.runtime) | set(on_head.runtime)
    tests = runtime | set(on_base.tests) | set(on_head.tests)
    return LockfileImpact(
        [pkg for pkg in SAF_PACKAGES if pkg in runtime],
        [pkg for pkg in SAF_PACKAGES if pkg in tests],
    )


def get_lockfile_impact() -> LockfileImpact:
    """Compare the pull request's ``uv.lock`` with the one at its merge base.

    If the comparison fails for any reason (unknown revision, unreadable or unexpected lockfile), every
    package is selected so that a problem here can only cost CI time and never hide a regression.
    """
    base_sha = os.environ.get("BASE_SHA", "")
    head_sha = os.environ.get("HEAD_SHA", "")
    try:
        _require_commit_sha(base_sha)
        _require_commit_sha(head_sha)
        merge_base = subprocess.check_output(["git", "merge-base", base_sha, head_sha], text=True).strip()
        impact = lockfile_impact(read_lockfile(merge_base), read_lockfile(head_sha))
    except Exception as error:  # Failing open: any analysis error must not block the pipeline.
        reason = f"{type(error).__name__}: {error}".replace("\n", " ")
        print(f"::warning title=uv.lock analysis failed::{reason}. Selecting all packages.")
        impact = _all_packages_impact()
    write_to_github_step_summary(
        f"### lockfile_impact:\n```json\n{json.dumps(impact._asdict(), indent=2)}\n```\n",
    )
    return impact


def write_output(name: str, value: str) -> None:
    """Append a multiline output to the ``GITHUB_OUTPUT`` file."""
    output_file = Path(os.environ["GITHUB_OUTPUT"])
    with output_file.open("a", encoding="utf-8") as f:
        f.write(f"{name}<<EOF\n{value}\nEOF\n")


def write_to_github_step_summary(content: str) -> None:
    """Append content to the GitHub step summary file."""
    summary_file = Path(os.environ["GITHUB_STEP_SUMMARY"])
    with summary_file.open("a", encoding="utf-8") as f:
        f.write(content + "\n")


def write_matrix_to_output(name: str, entries: list[dict[str, str]]) -> None:
    """Write a matrix as an output and echo it in the job summary."""
    value = json.dumps({"include": entries}, indent=2) if entries else "{}"
    write_output(name, value)
    write_to_github_step_summary(f"### {name}:\n```json\n{value}\n```\n")


def get_pr_changes() -> list[str]:
    pr_changes = json.loads(os.environ.get("PR_CHANGES_JSON") or "[]")
    write_output("pr_changes", json.dumps(list(pr_changes)))
    write_to_github_step_summary(
        f"### pr_changes:\n```json\n{json.dumps(list(pr_changes), indent=2)}\n```\n",
    )
    return pr_changes


def get_changed_packages(pr_changes: list[str], lockfile_packages: list[str] | tuple[str, ...] = ()) -> list[str]:
    """Select the packages to build and test: those changed by path plus those affected through ``uv.lock``."""
    changed_packages = [pkg for pkg in pr_changes if pkg in SAF_PACKAGES]
    changed_packages += [pkg for pkg in lockfile_packages if pkg not in changed_packages]
    write_matrix_to_output("packages_matrix", [{"library-name": pkg} for pkg in changed_packages])
    return changed_packages


def get_tests_matrix_entries(
    pr_changes: list[str],
    changed_packages: list[str],
    lockfile_tests_packages: list[str] | tuple[str, ...] = (),
) -> None:
    """Write the tests matrix.

    ``lockfile_tests_packages`` are packages whose tests are affected through ``uv.lock`` (for example by a
    test dependency) without their build changing. Product-specific end-to-end tests need licensed
    products and are only selected by path changes, never through ``uv.lock``.
    """
    tests_packages = [*changed_packages, *(pkg for pkg in lockfile_tests_packages if pkg not in changed_packages)]
    tests_matrix = [
        {
            "library-name": pkg,
            "tests-groups-file-path": f"{TESTS_DEFINITIONS_DIR}/{definition}.json",
            "working-directory": f"packages/{pkg}",
        }
        for pkg in tests_packages
        for definition in TESTS_DEFINITIONS_PER_TARGET.get(pkg, [])
    ]

    if "saf-product-manager" in changed_packages:
        for product in FLAGSHIP_PRODUCTS:
            if f"saf-product-manager-{product}" in pr_changes:
                tests_matrix.append(
                    {
                        "library-name": "saf-product-manager",
                        "tests-groups-file-path": f"{TESTS_DEFINITIONS_DIR}/saf-product-manager-{product}.json",
                        "working-directory": "packages/saf-product-manager",
                    },
                )

    if "examples" in pr_changes:
        tests_matrix.append(
            {
                "library-name": "examples",
                "tests-groups-file-path": f"{TESTS_DEFINITIONS_DIR}/examples.json",
                "working-directory": "examples",
            },
        )

    write_matrix_to_output(
        "tests_matrix",
        tests_matrix,
    )


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    pr_changes = get_pr_changes()
    impact = get_lockfile_impact() if "uv-lock" in pr_changes else LockfileImpact([], [])
    changed_packages = get_changed_packages(pr_changes, impact.runtime)
    get_tests_matrix_entries(pr_changes, changed_packages, impact.tests)
