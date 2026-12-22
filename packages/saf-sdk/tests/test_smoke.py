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

"""Smoke tests for the ``ansys-saf-sdk`` meta-package bundle.

The meta-package ships no code of its own (see ``[tool.setuptools] py-modules`` in ``pyproject.toml``); its only
purpose is to bundle a pinned set of SAF distributions. These tests confirm, against whatever environment they run
in, that:

* every distribution the meta-package pins as a core (always-installed) dependency is actually installed at a
  version that satisfies the pin;
* every distribution bundled by the meta-package (core or behind an optional extra) is importable, and all of the
  distributions installed in the current environment can be imported together, which guards against the bundled
  ``ansys``/``ansys.saf`` namespace packages clobbering one another;
* the full set of optional extras the meta-package is expected to expose is still declared.
"""

from __future__ import annotations

import importlib
import importlib.metadata as importlib_metadata

from packaging.requirements import Requirement
import pytest

META_PACKAGE_NAME = "ansys-saf-sdk"

# A representative top-level module to import for each distribution the meta-package bundles, used to confirm that
# the distribution is both installed and importable alongside the rest of the bundle.
BUNDLED_DISTRIBUTION_MODULES = {
    "ansys-bdm-api": "ansys.bdm.api",
    "ansys-bdm-shared-volume": "ansys.bdm.shared_volume",
    "ansys-saf-glow-engine": "ansys.saf.glow",
    "ansys-iam-oidc": "ansys.iam.oidc",
    "ansys-saf-product-configuration": "ansys.saf.product_configuration",
    "ansys-saf-product-manager": "ansys.saf.product_manager",
    "ansys-saf-desktop-installer": "ansys.saf.desktop.installer",
    "ansys-saf-desktop-orchestrator": "ansys.saf.desktop.orchestrator",
    "ansys-saf-projects-dashboard": "ansys_saf_projects_dashboard",
}

# Distributions that pyproject.toml lists under [project.dependencies], i.e. always installed with the bundle.
CORE_DISTRIBUTIONS = {
    "ansys-bdm-api",
    "ansys-bdm-shared-volume",
    "ansys-saf-glow-engine",
    "ansys-iam-oidc",
    "ansys-saf-product-configuration",
    "ansys-saf-product-manager",
}

EXPECTED_EXTRAS = {
    "core-dash",
    "core-pim",
    "core-hps",
    "core-test",
    "core-mcp",
    "core-all",
    "instance-management",
    "instance-management-fluent",
    "instance-management-aedt",
    "instance-management-optislang",
    "instance-management-geometry",
    "instance-management-mapdl",
    "instance-management-mechanical",
    "instance-management-visor",
    "instance-management-all",
    "desktop",
    "ui",
    "build",
    "all",
}


def _is_installed(distribution_name: str) -> bool:
    try:
        importlib_metadata.version(distribution_name)
    except importlib_metadata.PackageNotFoundError:
        return False
    return True


def _bundled_requirements() -> list[Requirement]:
    raw_requirements = importlib_metadata.requires(META_PACKAGE_NAME) or []
    return [Requirement(raw_requirement) for raw_requirement in raw_requirements]


BUNDLED_REQUIREMENTS = _bundled_requirements()
CORE_REQUIREMENTS = [requirement for requirement in BUNDLED_REQUIREMENTS if requirement.marker is None]


def test_core_distributions_are_declared() -> None:
    """The meta-package must keep declaring every expected core (always-installed) distribution."""
    declared_names = {requirement.name for requirement in CORE_REQUIREMENTS}
    assert declared_names >= CORE_DISTRIBUTIONS


def test_expected_extras_are_declared() -> None:
    """The meta-package must keep exposing every optional extra solutions depend on to opt into a subset."""
    declared_extras = set(importlib_metadata.metadata(META_PACKAGE_NAME).get_all("Provides-Extra") or [])
    assert declared_extras >= EXPECTED_EXTRAS


@pytest.mark.parametrize("requirement", CORE_REQUIREMENTS, ids=[requirement.name for requirement in CORE_REQUIREMENTS])
def test_core_distribution_installed_at_pinned_version(requirement: Requirement) -> None:
    """Every core dependency pinned by the meta-package must be installed at a version satisfying that pin."""
    installed_version = importlib_metadata.version(requirement.name)
    assert requirement.specifier.contains(installed_version, prereleases=True), (
        f"Installed {requirement.name} {installed_version} does not satisfy pinned requirement '{requirement}'."
    )


@pytest.mark.parametrize(
    ("distribution_name", "import_module"),
    list(BUNDLED_DISTRIBUTION_MODULES.items()),
    ids=list(BUNDLED_DISTRIBUTION_MODULES.keys()),
)
def test_bundled_distribution_is_importable(distribution_name: str, import_module: str) -> None:
    """Every bundled distribution installed in the current environment must be importable."""
    if not _is_installed(distribution_name):
        pytest.skip(f"{distribution_name} is not installed in this environment (its optional extra was not selected)")
    importlib.import_module(import_module)


def test_installed_bundled_namespaces_coexist() -> None:
    """Importing every installed bundled distribution together must not raise.

    This guards against the shared ``ansys``/``ansys.saf`` namespace packages from different bundled distributions
    clobbering one another once they are all installed side by side, which individually importing each distribution
    (as ``test_bundled_distribution_is_importable`` does) would not necessarily catch.
    """
    installed_modules = [
        import_module
        for distribution_name, import_module in BUNDLED_DISTRIBUTION_MODULES.items()
        if _is_installed(distribution_name)
    ]
    assert installed_modules, "No bundled distributions are installed; the test environment is incomplete."
    for import_module in installed_modules:
        importlib.import_module(import_module)
