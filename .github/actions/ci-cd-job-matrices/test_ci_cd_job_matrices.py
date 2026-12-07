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
# dependencies = ["pytest>=8"]
# ///

"""Tests for ``ci_cd_job_matrices.py``.

Run with ``uv run .github/actions/ci-cd-job-matrices/test_ci_cd_job_matrices.py``.
"""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from ci_cd_job_matrices import (
    SAF_PACKAGES,
    TESTS_DEFINITIONS_DIR,
    TESTS_DEFINITIONS_PER_TARGET,
    get_changed_packages,
    get_pr_changes,
    get_tests_matrix_entries,
    lockfile_affected_packages,
    write_matrix_to_output,
    write_output,
    write_to_github_step_summary,
)


@pytest.fixture
def github_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide ``GITHUB_OUTPUT`` and ``GITHUB_STEP_SUMMARY`` environment variables for each test.

    Sets up temporary output and summary files and patches the necessary environment variables.
    Automatically cleans up after the test completes.

    Args:
        tmp_path: pytest temporary directory for this test.
        monkeypatch: pytest fixture for environment variable patching.

    Yields:
        Tuple of (output_file, summary_file) paths.
    """
    output_file = tmp_path / "output.txt"
    summary_file = tmp_path / "summary.md"
    output_file.touch()
    summary_file.touch()

    monkeypatch.setenv("GITHUB_OUTPUT", str(output_file))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_file))

    return output_file, summary_file


def parse_outputs(output_file: Path) -> dict[str, str]:
    """Parse the ``name<<EOF ... EOF`` blocks written to the output file."""
    outputs: dict[str, str] = {}
    lines = output_file.read_text(encoding="utf-8").splitlines()
    index = 0
    while index < len(lines):
        name, _, delimiter = lines[index].partition("<<")
        assert delimiter == "EOF"
        index += 1
        start = index
        while lines[index] != "EOF":
            index += 1
        outputs[name] = "\n".join(lines[start:index])
        index += 1
    return outputs


def read_summary(summary_file: Path) -> str:
    """Read the GitHub step summary file content."""
    return summary_file.read_text(encoding="utf-8")

class TestWriteOutput:
    """Test the write_output function with various input types."""

    @pytest.mark.parametrize(
        ("key", "value", "validator"),
        [
            ("single_key", "single_value", lambda v: v == "single_value"),
            (
                "multiline_key",
                "line1\nline2\nline3",
                lambda v: v == "line1\nline2\nline3",
            ),
            (
                "json_key",
                json.dumps({"key": "value"}),
                lambda v: json.loads(v) == {"key": "value"},
            ),
            ("empty_key", "", lambda v: v == ""),
            ("long_value", "x" * 1000, lambda v: len(v) == 1000),
        ],
        ids=["single_line", "multiline", "json", "empty", "long_value"],
    )
    def test_write_output_types(self, github_env: tuple[Path, Path], key: str, value: str, validator):
        """Test writing different types of output values."""
        output_file, _ = github_env
        write_output(key, value)

        outputs = parse_outputs(output_file)
        assert key in outputs
        assert validator(outputs[key])

    def test_write_multiple_outputs(self, github_env: tuple[Path, Path]):
        """Multiple outputs can be written sequentially."""
        output_file, _ = github_env
        write_output("key1", "value1")
        write_output("key2", "value2")
        write_output("key3", "value3")

        outputs = parse_outputs(output_file)
        assert outputs["key1"] == "value1"
        assert outputs["key2"] == "value2"
        assert outputs["key3"] == "value3"

class TestWriteToGithubStepSummary:
    """Test the write_to_github_step_summary function."""

    def test_write_single_line_summary(self, github_env: tuple[Path, Path]):
        """Single line summary is written correctly."""
        _, summary_file = github_env
        write_to_github_step_summary("Summary line")

        summary = read_summary(summary_file)
        assert "Summary line" in summary

    def test_write_multiline_summary(self, github_env: tuple[Path, Path]):
        """Multiline summary is written correctly."""
        _, summary_file = github_env
        content = "Line 1\nLine 2\nLine 3"
        write_to_github_step_summary(content)

        summary = read_summary(summary_file)
        assert content in summary

    def test_write_markdown_summary(self, github_env: tuple[Path, Path]):
        """Markdown formatted summary is written correctly."""
        _, summary_file = github_env
        markdown_content = "## Header\n- Item 1\n- Item 2"
        write_to_github_step_summary(markdown_content)

        summary = read_summary(summary_file)
        assert "## Header" in summary
        assert "- Item 1" in summary

    def test_write_multiple_summaries(self, github_env: tuple[Path, Path]):
        """Multiple summary writes are appended."""
        _, summary_file = github_env
        write_to_github_step_summary("First summary")
        write_to_github_step_summary("Second summary")

        summary = read_summary(summary_file)
        assert "First summary" in summary
        assert "Second summary" in summary

class TestWriteMatrixToOutput:
    """Test the write_matrix_to_output function."""

    def test_write_empty_matrix(self, github_env: tuple[Path, Path]):
        """Empty matrix is written as empty JSON object."""
        output_file, summary_file = github_env
        write_matrix_to_output("empty_matrix", [])

        outputs = parse_outputs(output_file)
        assert outputs["empty_matrix"] == "{}"

        summary = read_summary(summary_file)
        assert "### empty_matrix:" in summary
        assert "{}" in summary

    def test_write_single_entry_matrix(self, github_env: tuple[Path, Path]):
        """Single entry matrix is written correctly."""
        output_file, summary_file = github_env
        entries = [{"key": "value"}]
        write_matrix_to_output("single_matrix", entries)

        outputs = parse_outputs(output_file)
        matrix = json.loads(outputs["single_matrix"])
        assert matrix["include"] == entries

        summary = read_summary(summary_file)
        assert "### single_matrix:" in summary

    def test_write_multiple_entries_matrix(self, github_env: tuple[Path, Path]):
        """Multiple entries matrix is written correctly."""
        output_file, summary_file = github_env
        entries = [
            {"library-name": "pkg1"},
            {"library-name": "pkg2"},
            {"library-name": "pkg3"},
        ]
        write_matrix_to_output("multi_matrix", entries)

        outputs = parse_outputs(output_file)
        matrix = json.loads(outputs["multi_matrix"])
        assert matrix["include"] == entries
        assert len(matrix["include"]) == 3

    def test_matrix_includes_summary_header(self, github_env: tuple[Path, Path]):
        """Matrix name appears in summary as a header."""
        _, summary_file = github_env
        write_matrix_to_output("test_matrix", [{"item": "value"}])

        summary = read_summary(summary_file)
        assert "### test_matrix:" in summary
        assert "```json" in summary

    def test_matrix_json_formatting(self, github_env: tuple[Path, Path]):
        """Matrix JSON is properly formatted with indentation."""
        output_file, _ = github_env
        entries = [{"key1": "value1"}, {"key2": "value2"}]
        write_matrix_to_output("formatted_matrix", entries)

        outputs = parse_outputs(output_file)
        # The output should be valid JSON that can be parsed
        matrix = json.loads(outputs["formatted_matrix"])
        assert "include" in matrix
        assert len(matrix["include"]) == 2

class TestGetPrChanges:
    """Test the get_pr_changes function."""

    def test_get_pr_changes_empty(self, github_env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch):
        """Empty PR changes returns empty list."""
        monkeypatch.delenv("PR_CHANGES_JSON", raising=False)
        result = get_pr_changes()

        assert result == []

    def test_get_pr_changes_single_package(self, github_env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch):
        """Single package in PR changes is returned."""
        monkeypatch.setenv("PR_CHANGES_JSON", json.dumps(["glow-engine"]))
        result = get_pr_changes()

        assert result == ["glow-engine"]

    def test_get_pr_changes_multiple_packages(self, github_env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch):
        """Multiple packages in PR changes are returned."""
        packages = ["glow-engine", "saf-cli", "saf-testing"]
        monkeypatch.setenv("PR_CHANGES_JSON", json.dumps(packages))
        result = get_pr_changes()

        assert result == packages

    def test_get_pr_changes_outputs_matrix(self, github_env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch):
        """PR changes are written to output as a list."""
        output_file, _ = github_env
        packages = ["pkg1", "pkg2"]
        monkeypatch.setenv("PR_CHANGES_JSON", json.dumps(packages))
        get_pr_changes()

        outputs = parse_outputs(output_file)
        assert "pr_changes" in outputs
        pr_changes_list = json.loads(outputs["pr_changes"])
        assert len(pr_changes_list) == 2


@pytest.fixture
def lock_graph() -> dict:
    """Provide a small workspace graph with runtime and test dependencies."""
    return {
        "version": 1,
        "manifest": {"members": ["workspace", "engine", "cli"]},
        "package": [
            {
                "name": "workspace",
                "source": {"virtual": "."},
                "dev-dependencies": {
                    "tests": [{"name": "pytest"}],
                    "tests-glow-engine": [{"name": "engine-test"}],
                },
            },
            {
                "name": "engine",
                "source": {"editable": "packages/glow-engine"},
                "dependencies": [{"name": "runtime"}],
                "optional-dependencies": {"feature": [{"name": "optional"}]},
            },
            {"name": "cli", "source": {"editable": "packages/saf-cli"}},
            {"name": "runtime", "version": "1", "dependencies": [{"name": "transitive"}]},
            {"name": "transitive", "version": "1"},
            {"name": "optional", "version": "1"},
            {"name": "engine-test", "version": "1"},
            {"name": "pytest", "version": "1"},
            {"name": "unrelated", "version": "1"},
        ],
    }


class TestLockfileImpact:
    @pytest.mark.parametrize(
        ("dependency", "expected"),
        [
            ("runtime", ["glow-engine"]),
            ("transitive", ["glow-engine"]),
            ("optional", ["glow-engine"]),
            ("engine-test", ["glow-engine"]),
            ("pytest", ["glow-engine", "saf-cli"]),
            ("unrelated", []),
        ],
    )
    def test_dependency_changes(self, lock_graph: dict, dependency: str, expected: list[str]):
        updated = deepcopy(lock_graph)
        next(pkg for pkg in updated["package"] if pkg["name"] == dependency)["version"] = "2"
        assert lockfile_affected_packages(lock_graph, updated) == expected

    def test_removed_dependency_and_group_change(self, lock_graph: dict):
        updated = deepcopy(lock_graph)
        updated["package"][1]["dependencies"] = []
        updated["package"] = [pkg for pkg in updated["package"] if pkg["name"] not in {"runtime", "transitive"}]
        assert lockfile_affected_packages(lock_graph, updated) == ["glow-engine"]

        updated = deepcopy(lock_graph)
        updated["package"][0]["dev-dependencies"]["tests-glow-engine"] = []
        assert lockfile_affected_packages(lock_graph, updated) == ["glow-engine"]

    def test_workspace_dependency_and_global_settings(self, lock_graph: dict):
        lock_graph["package"][2]["dependencies"] = [{"name": "engine"}]
        updated = deepcopy(lock_graph)
        next(pkg for pkg in updated["package"] if pkg["name"] == "transitive")["version"] = "2"
        assert lockfile_affected_packages(lock_graph, updated) == ["glow-engine", "saf-cli"]
        updated["requires-python"] = ">=3.12"
        assert lockfile_affected_packages(lock_graph, updated) == SAF_PACKAGES
        assert lockfile_affected_packages(None, updated) == SAF_PACKAGES

    def test_only_selected_transitive_extras_are_followed(self, lock_graph: dict):
        runtime = next(pkg for pkg in lock_graph["package"] if pkg["name"] == "runtime")
        runtime["optional-dependencies"] = {"feature": [{"name": "unrelated"}]}
        updated = deepcopy(lock_graph)
        next(pkg for pkg in updated["package"] if pkg["name"] == "unrelated")["version"] = "2"
        assert lockfile_affected_packages(lock_graph, updated) == []
        lock_graph["package"][1]["dependencies"][0]["extra"] = ["feature"]
        updated["package"][1]["dependencies"][0]["extra"] = ["feature"]
        assert lockfile_affected_packages(lock_graph, updated) == ["glow-engine"]

    def test_pr_merge_base_and_matrices(self, tmp_path: Path, github_env: tuple[Path, Path], monkeypatch):
        def git(*args: str) -> str:
            return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()

        git("init")
        git("config", "user.email", "test@example.com")
        git("config", "user.name", "Test")
        lock = tmp_path / "uv.lock"
        lock.write_text(
            'version = 1\n'
            '[[package]]\nname = "engine"\nsource = { editable = "packages/glow-engine" }\n'
            'dependencies = [{ name = "runtime" }]\n'
            '[[package]]\nname = "runtime"\nversion = "1"\n',
            encoding="utf-8",
        )
        git("add", "uv.lock")
        git("commit", "-m", "base")
        git("branch", "feature")
        (tmp_path / "base-only").write_text("base", encoding="utf-8")
        git("add", "base-only")
        git("commit", "-m", "base advances")
        base = git("rev-parse", "HEAD")
        git("switch", "feature")
        lock.write_text(lock.read_text(encoding="utf-8").replace('version = "1"', 'version = "2"'), encoding="utf-8")
        git("add", "uv.lock")
        git("commit", "-m", "update dependency")
        head = git("rev-parse", "HEAD")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("BASE_SHA", base)
        monkeypatch.setenv("HEAD_SHA", head)
        monkeypatch.setenv("EVENT_NAME", "pull_request")
        monkeypatch.setenv("PR_CHANGES_JSON", json.dumps(["uv-lock", "saf-cli"]))

        changes = get_pr_changes()
        packages = get_changed_packages(changes)
        get_tests_matrix_entries(changes, packages)
        outputs = parse_outputs(github_env[0])
        assert changes == ["uv-lock", "saf-cli", "glow-engine"]
        assert json.loads(outputs["packages_matrix"])["include"] == [
            {"library-name": "saf-cli"}, {"library-name": "glow-engine"},
        ]
        assert {entry["library-name"] for entry in json.loads(outputs["tests_matrix"])["include"]} == {
            "saf-cli", "glow-engine",
        }

    def test_pr_changes_adds_lockfile_packages(self, github_env, monkeypatch):
        monkeypatch.setenv("PR_CHANGES_JSON", json.dumps(["uv-lock", "saf-cli"]))
        monkeypatch.setattr("ci_cd_job_matrices.get_lockfile_affected_packages", lambda: ["glow-engine", "saf-cli"])
        changes = get_pr_changes()
        assert changes == ["uv-lock", "saf-cli", "glow-engine"]
        assert json.loads(parse_outputs(github_env[0])["pr_changes"]) == changes


class TestGetChangedPackages:
    """Test the get_changed_packages function."""

    def test_get_changed_packages_empty_input(self, github_env: tuple[Path, Path]):
        """Empty input returns empty list."""
        result = get_changed_packages([])
        assert result == []

    def test_get_changed_packages_single_valid_package(self, github_env: tuple[Path, Path]):
        """Single valid package is returned."""
        result = get_changed_packages(["glow-engine"])
        assert result == ["glow-engine"]

    def test_get_changed_packages_multiple_valid_packages(self, github_env: tuple[Path, Path]):
        """Multiple valid packages are returned."""
        packages = ["glow-engine", "saf-cli", "saf-testing"]
        result = get_changed_packages(packages)
        assert result == packages

    def test_get_changed_packages_filters_invalid_packages(self, github_env: tuple[Path, Path]):
        """Invalid packages are filtered out."""
        packages = ["glow-engine", "invalid-pkg", "saf-cli"]
        result = get_changed_packages(packages)
        assert result == ["glow-engine", "saf-cli"]
        assert "invalid-pkg" not in result

    def test_get_changed_packages_all_invalid_packages(self, github_env: tuple[Path, Path]):
        """All invalid packages returns empty list."""
        packages = ["unknown-pkg", "fake-pkg"]
        result = get_changed_packages(packages)
        assert result == []

    def test_get_changed_packages_preserves_order(self, github_env: tuple[Path, Path]):
        """Package order is preserved."""
        packages = ["saf-testing", "glow-engine", "saf-cli"]
        result = get_changed_packages(packages)
        assert result == packages

    def test_get_changed_packages_all_valid_packages(self, github_env: tuple[Path, Path]):
        """All SAF packages can be in the input."""
        result = get_changed_packages(SAF_PACKAGES)
        assert result == SAF_PACKAGES

    def test_get_changed_packages_includes_moon_packages(self, github_env: tuple[Path, Path]):
        """Moon-managed packages are included in the package matrix."""
        output_file, _ = github_env
        result = get_changed_packages(["bdm-python-api", "glow-engine"])

        assert result == ["bdm-python-api", "glow-engine"]
        outputs = parse_outputs(output_file)
        assert json.loads(outputs["packages_matrix"]) == {
            "include": [
                {"library-name": "bdm-python-api"},
                {"library-name": "glow-engine"},
            ],
        }


class TestGetTestsMatrixEntries:
    """Test the get_tests_matrix_entries function."""

    def test_get_tests_matrix_empty_packages(self, github_env: tuple[Path, Path]):
        """Empty packages returns empty matrix."""
        output_file, _ = github_env
        get_tests_matrix_entries([], [])

        outputs = parse_outputs(output_file)
        assert outputs["tests_matrix"] == "{}"

    def test_get_tests_matrix_single_package_single_definition(self, github_env: tuple[Path, Path]):
        """Single package with single test definition."""
        output_file, _ = github_env
        get_tests_matrix_entries(["saf-testing"], ["saf-testing"])

        outputs = parse_outputs(output_file)
        matrix = json.loads(outputs["tests_matrix"])
        assert len(matrix["include"]) == 1
        assert matrix["include"][0]["library-name"] == "saf-testing"
        assert "saf-testing.json" in matrix["include"][0]["tests-groups-file-path"]

    def test_get_tests_matrix_examples(self, github_env: tuple[Path, Path]):
        """Examples changes produce an examples test entry."""
        output_file, _ = github_env
        get_tests_matrix_entries(["examples"], [])

        outputs = parse_outputs(output_file)
        matrix = json.loads(outputs["tests_matrix"])
        # Examples run from the examples directory with their dedicated definition.
        assert matrix["include"] == [
            {
                "library-name": "examples",
                "tests-groups-file-path": f"{TESTS_DEFINITIONS_DIR}/examples.json",
                "working-directory": "examples",
            },
        ]

    def test_get_tests_matrix_single_package_multiple_definitions(self, github_env: tuple[Path, Path]):
        """Single package with multiple test definitions."""
        output_file, _ = github_env
        get_tests_matrix_entries(["glow-engine"], ["glow-engine"])

        outputs = parse_outputs(output_file)
        matrix = json.loads(outputs["tests_matrix"])
        assert len(matrix["include"]) == 2  # glow-engine and glow-engine-extended
        library_names = [e["library-name"] for e in matrix["include"]]
        assert all(name == "glow-engine" for name in library_names)

    def test_get_tests_matrix_multiple_packages(self, github_env: tuple[Path, Path]):
        """Multiple packages with varying definitions."""
        output_file, _ = github_env
        get_tests_matrix_entries(["glow-engine", "saf-iam-oidc"], ["glow-engine", "saf-iam-oidc"])

        outputs = parse_outputs(output_file)
        matrix = json.loads(outputs["tests_matrix"])
        # glow-engine has 2 definitions, saf-iam-oidc has 1
        assert len(matrix["include"]) == 3

    def test_get_tests_matrix_unknown_package(self, github_env: tuple[Path, Path]):
        """Unknown package is ignored."""
        output_file, _ = github_env
        get_tests_matrix_entries(["unknown-package"], ["unknown-package"])

        outputs = parse_outputs(output_file)
        assert outputs["tests_matrix"] == "{}"

    def test_get_tests_matrix_mixed_valid_invalid_packages(self, github_env: tuple[Path, Path]):
        """Only valid packages are included."""
        output_file, _ = github_env
        get_tests_matrix_entries(
            ["glow-engine", "unknown-package", "saf-testing"],
            ["glow-engine", "unknown-package", "saf-testing"],
        )

        outputs = parse_outputs(output_file)
        matrix = json.loads(outputs["tests_matrix"])
        # glow-engine (2) + saf-testing (1) = 3 entries
        assert len(matrix["include"]) == 3
        names = [e["library-name"] for e in matrix["include"]]
        assert "unknown-package" not in names

    def test_get_tests_matrix_file_paths_are_correct(self, github_env: tuple[Path, Path]):
        """File paths in matrix entries are correct."""
        output_file, _ = github_env
        get_tests_matrix_entries(["saf-testing"], ["saf-testing"])

        outputs = parse_outputs(output_file)
        matrix = json.loads(outputs["tests_matrix"])
        file_path = matrix["include"][0]["tests-groups-file-path"]
        assert file_path.startswith(TESTS_DEFINITIONS_DIR)
        assert file_path.endswith("saf-testing.json")

    def test_get_tests_matrix_outputs_to_summary(self, github_env: tuple[Path, Path]):
        """Tests matrix is written to summary."""
        _, summary_file = github_env
        get_tests_matrix_entries(["glow-engine"], ["glow-engine"])

        summary = read_summary(summary_file)
        assert "### tests_matrix:" in summary

    def test_get_tests_matrix_includes_changed_product_manager_products(self, github_env: tuple[Path, Path]):
        """Product-specific matrices are included when their labels and parent package changed."""
        output_file, _ = github_env
        get_tests_matrix_entries(
            [
                "saf-product-manager",
                "saf-product-manager-aedt",
                "saf-product-manager-fluent",
            ],
            ["saf-product-manager"],
        )

        outputs = parse_outputs(output_file)
        matrix = json.loads(outputs["tests_matrix"])
        assert len(matrix["include"]) == 3
        assert {entry["library-name"] for entry in matrix["include"]} == {"saf-product-manager"}
        assert {entry["tests-groups-file-path"] for entry in matrix["include"]} == {
            f"{TESTS_DEFINITIONS_DIR}/saf-product-manager.json",
            f"{TESTS_DEFINITIONS_DIR}/saf-product-manager-aedt.json",
            f"{TESTS_DEFINITIONS_DIR}/saf-product-manager-fluent.json",
        }

    def test_get_tests_matrix_excludes_product_manager_products_without_parent(self, github_env: tuple[Path, Path]):
        """Product-specific matrices require a change to saf-product-manager."""
        output_file, _ = github_env
        get_tests_matrix_entries(["saf-product-manager-aedt"], [])

        outputs = parse_outputs(output_file)
        assert outputs["tests_matrix"] == "{}"


class TestIntegration:
    """Integration tests for the full workflow."""

    def test_full_workflow_no_changes(self, github_env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch):
        """Full workflow with no changes produces correct output."""
        output_file, summary_file = github_env
        monkeypatch.delenv("PR_CHANGES_JSON", raising=False)

        pr_changes = get_pr_changes()
        changed_packages = get_changed_packages(pr_changes)
        get_tests_matrix_entries(pr_changes, changed_packages)

        outputs = parse_outputs(output_file)
        assert outputs["tests_matrix"] == "{}"

    def test_full_workflow_with_changes(self, github_env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch):
        """Full workflow with multiple packages."""
        output_file, summary_file = github_env
        monkeypatch.setenv(
            "PR_CHANGES_JSON",
            json.dumps(["bdm-python-api", "glow-engine", "saf-cli", "examples"]),
        )

        pr_changes = get_pr_changes()
        changed_packages = get_changed_packages(pr_changes)
        get_tests_matrix_entries(pr_changes, changed_packages)

        outputs = parse_outputs(output_file)

        # Check all matrices are present
        assert "tests_matrix" in outputs

        # Verify that the working directory for examples is correctly set
        tests = json.loads(outputs["tests_matrix"])
        examples_entries = [entry for entry in tests["include"] if entry["library-name"] == "examples"]
        assert examples_entries == [
            {
                "library-name": "examples",
                "tests-groups-file-path": f"{TESTS_DEFINITIONS_DIR}/examples.json",
                "working-directory": "examples",
            },
        ]

    def test_full_workflow_summary_content(self, github_env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch):
        """All matrices appear in the step summary."""
        _, summary_file = github_env
        monkeypatch.setenv("PR_CHANGES_JSON", json.dumps(["glow-engine"]))

        pr_changes = get_pr_changes()
        changed_packages = get_changed_packages(pr_changes)
        get_tests_matrix_entries(pr_changes, changed_packages)

        summary = read_summary(summary_file)
        assert "### pr_changes:" in summary
        assert "### packages_matrix:" in summary
        assert "### tests_matrix:" in summary
        assert summary.count("```json") == 3


class TestDataValidation:
    """Validate that test data files exist and constants are correct."""

    def test_tests_definitions_files_exist(self) -> None:
        """Every referenced test group definition file exists in the repository."""
        repository_root = Path(__file__).parents[3]
        for definitions in TESTS_DEFINITIONS_PER_TARGET.values():
            for definition in definitions:
                file_path = repository_root / TESTS_DEFINITIONS_DIR / f"{definition}.json"
                assert file_path.is_file(), f"Test definition file not found: {file_path}"

    def test_saf_packages_list_is_not_empty(self) -> None:
        """SAF_PACKAGES list is not empty."""
        assert len(SAF_PACKAGES) > 0

    def test_all_packages_have_test_definitions(self) -> None:
        """All SAF packages have test definitions."""
        for package in SAF_PACKAGES:
            assert package in TESTS_DEFINITIONS_PER_TARGET


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, *sys.argv[1:]] if sys.argv[1:] else [__file__, "-v"]))
