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
import subprocess
import tomllib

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


def read_lockfile(ref: str) -> dict | None:
    """Read the root lockfile at a verified Git revision, or None if absent."""
    subprocess.run(["git", "rev-parse", "--verify", f"{ref}^{{commit}}"], check=True, capture_output=True)
    paths = subprocess.check_output(["git", "ls-tree", "--name-only", ref, "--", "uv.lock"], text=True)
    if not paths.strip():
        return None
    content = subprocess.check_output(["git", "show", f"{ref}:uv.lock"])
    return tomllib.loads(content.decode("utf-8"))


def reaches_changed_package(
    member: dict, groups: dict, selected_groups: tuple[str, ...], packages: dict[str, list[dict]], changed: set[str]
) -> bool:
    """Traverse dependencies and requested extras, retaining all locked variants."""
    pending = [(member["name"], (), True)]
    pending.extend(
        (dep["name"], tuple(dep.get("extra", [])), False)
        for group in selected_groups
        for dep in groups.get(group, [])
    )
    seen: set[tuple[str, tuple[str, ...], bool]] = set()
    while pending:
        name, extras, all_extras = pending.pop()
        state = (name, extras, all_extras)
        if state in seen:
            continue
        seen.add(state)
        if name in changed:
            return True
        for package in packages.get(name, []):
            dependencies = list(package.get("dependencies", []))
            optional = package.get("optional-dependencies", {})
            for extra in optional if all_extras else extras:
                dependencies.extend(optional.get(extra, []))
            pending.extend((dep["name"], tuple(dep.get("extra", [])), False) for dep in dependencies)
    return False


def lockfile_affected_packages(base: dict | None, head: dict | None) -> list[str]:
    """Find workspace members affected by changes in either lockfile graph.

    Follow all locked variants and markers conservatively, because CI tests
    several environments. Include all member extras, selected dependency extras,
    and shared and package-specific test groups.
    """
    if base is None or head is None:
        return list(SAF_PACKAGES)

    def global_settings(lock: dict) -> dict:
        settings = {key: value for key, value in lock.items() if key not in {"package", "manifest"}}
        settings["manifest"] = {key: value for key, value in lock.get("manifest", {}).items() if key != "members"}
        return settings

    if global_settings(base) != global_settings(head):
        return list(SAF_PACKAGES)

    def packages_by_name(lock: dict) -> dict[str, list[dict]]:
        result: dict[str, list[dict]] = {}
        for package in lock.get("package", []):
            result.setdefault(package["name"], []).append(package)
        return result

    old_packages = packages_by_name(base)
    new_packages = packages_by_name(head)
    changed = {
        name
        for name in old_packages.keys() | new_packages.keys()
        if old_packages.get(name) != new_packages.get(name)
    }

    affected: set[str] = set()
    for lock, other_lock, packages in ((base, head, old_packages), (head, base, new_packages)):
        workspace = next(
            (package for package in lock.get("package", []) if package.get("source", {}).get("virtual") == "."),
            None,
        )
        groups = workspace.get("dev-dependencies", {}) if workspace else {}
        other_workspace = next(
            (
                package
                for package in other_lock.get("package", [])
                if package.get("source", {}).get("virtual") == "."
            ),
            None,
        )
        other_groups = other_workspace.get("dev-dependencies", {}) if other_workspace else {}

        for member in lock.get("package", []):
            path = member.get("source", {}).get("editable", "")
            if not path.startswith("packages/") or path.removeprefix("packages/") not in SAF_PACKAGES:
                continue
            target = path.removeprefix("packages/")
            test_group = "tests-desktop-installer" if target == "saf-desktop-installer" else f"tests-{target}"
            selected_groups = ("dev", "tests", test_group)
            if any(groups.get(group, []) != other_groups.get(group, []) for group in selected_groups):
                affected.add(target)
                continue
            if reaches_changed_package(member, groups, selected_groups, packages, changed):
                affected.add(target)

    return [package for package in SAF_PACKAGES if package in affected]


def get_lockfile_affected_packages() -> list[str]:
    """Compare lockfiles using the same revisions as the path filter."""
    base = os.environ["BASE_SHA"]
    head = os.environ["HEAD_SHA"]
    if os.environ["EVENT_NAME"] == "pull_request":
        base = subprocess.check_output(["git", "merge-base", base, head], text=True).strip()
    return lockfile_affected_packages(read_lockfile(base), read_lockfile(head))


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
    if "uv-lock" in pr_changes:
        pr_changes.extend(pkg for pkg in get_lockfile_affected_packages() if pkg not in pr_changes)
    write_output("pr_changes", json.dumps(list(pr_changes)))
    write_to_github_step_summary(
        f"### pr_changes:\n```json\n{json.dumps(list(pr_changes), indent=2)}\n```\n",
    )
    return pr_changes


def get_changed_packages(pr_changes: list[str]) -> list[str]:
    changed_packages = [pkg for pkg in pr_changes if pkg in SAF_PACKAGES]
    write_matrix_to_output("packages_matrix", [{"library-name": pkg} for pkg in changed_packages])
    return changed_packages


def get_tests_matrix_entries(pr_changes: list[str], changed_packages: list[str]) -> None:
    tests_matrix = [
        {
            "library-name": pkg,
            "tests-groups-file-path": f"{TESTS_DEFINITIONS_DIR}/{definition}.json",
            "working-directory": f"packages/{pkg}",
        }
        for pkg in changed_packages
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
    changed_packages = get_changed_packages(pr_changes)
    get_tests_matrix_entries(pr_changes, changed_packages)
