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
import re
import subprocess
import sys
import tomllib

from ci_cd_job_matrices import (
    BUILD_GROUP_PER_PACKAGE,
    SAF_PACKAGES,
    SHARED_TESTS_GROUP,
    TESTS_DEFINITIONS_DIR,
    TESTS_DEFINITIONS_PER_TARGET,
    TESTS_GROUP_PER_PACKAGE,
    LockfileImpact,
    get_changed_packages,
    get_lockfile_impact,
    get_pr_changes,
    get_tests_matrix_entries,
    lockfile_impact,
    write_matrix_to_output,
    write_output,
    write_to_github_step_summary,
)
import pytest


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
    """Provide a small workspace graph with runtime, build and test dependencies."""
    return {
        "version": 1,
        "manifest": {"members": ["workspace", "engine", "cli", "dashboard"]},
        "package": [
            {
                "name": "workspace",
                "source": {"virtual": "."},
                "dev-dependencies": {
                    "dev": [{"name": "linter"}, {"name": "pytest"}],
                    "tests": [{"name": "pytest"}],
                    "tests-glow-engine": [{"name": "engine-test"}],
                    "build-saf-projects-dashboard": [{"name": "builder"}],
                },
            },
            {
                "name": "engine",
                "source": {"editable": "packages/glow-engine"},
                "dependencies": [{"name": "runtime"}],
                "optional-dependencies": {"feature": [{"name": "optional"}]},
            },
            {"name": "cli", "source": {"editable": "packages/saf-cli"}},
            {"name": "dashboard", "source": {"editable": "packages/saf-projects-dashboard"}},
            {"name": "runtime", "version": "1", "dependencies": [{"name": "transitive"}]},
            {"name": "transitive", "version": "1"},
            {"name": "optional", "version": "1"},
            {"name": "engine-test", "version": "1"},
            {"name": "builder", "version": "1"},
            {"name": "linter", "version": "1"},
            {"name": "pytest", "version": "1"},
            {"name": "unrelated", "version": "1"},
        ],
    }


def bump(lock: dict, name: str) -> dict:
    """Return a copy of the lock in which one package has a new version."""
    updated = deepcopy(lock)
    next(pkg for pkg in updated["package"] if pkg["name"] == name)["version"] = "2"
    return updated


ALL_MEMBERS = ["glow-engine", "saf-cli", "saf-projects-dashboard"]
EVERYTHING = LockfileImpact(SAF_PACKAGES, SAF_PACKAGES)


class TestLockfileImpact:
    """Test the lockfile_impact function on a small synthetic graph."""

    @pytest.mark.parametrize(
        ("dependency", "runtime", "tests"),
        [
            ("runtime", ["glow-engine"], ["glow-engine"]),
            ("transitive", ["glow-engine"], ["glow-engine"]),
            ("optional", ["glow-engine"], ["glow-engine"]),
            ("builder", ["saf-projects-dashboard"], ["saf-projects-dashboard"]),
            ("engine-test", [], ["glow-engine"]),
            ("pytest", [], ALL_MEMBERS),
            ("linter", [], []),
            ("unrelated", [], []),
        ],
        ids=["runtime", "transitive", "own-extra", "build-group", "package-tests", "shared-tests", "dev", "unrelated"],
    )
    def test_dependency_changes(self, lock_graph: dict, dependency: str, runtime: list[str], tests: list[str]):
        """A package is rebuilt only for runtime or build dependencies; test dependencies only rerun tests."""
        impact = lockfile_impact(lock_graph, bump(lock_graph, dependency))
        assert impact == LockfileImpact(runtime, tests)

    @pytest.mark.parametrize(
        ("group", "runtime", "tests"),
        [
            ("dev", [], []),
            ("tests", [], ALL_MEMBERS),
            ("tests-glow-engine", [], ["glow-engine"]),
            ("build-saf-projects-dashboard", ["saf-projects-dashboard"], ["saf-projects-dashboard"]),
        ],
    )
    def test_group_membership_changes(self, lock_graph: dict, group: str, runtime: list[str], tests: list[str]):
        """Emptying a group affects the packages using it, even though no locked version changed."""
        updated = deepcopy(lock_graph)
        updated["package"][0]["dev-dependencies"][group] = []
        assert lockfile_impact(lock_graph, updated) == LockfileImpact(runtime, tests)

    def test_removed_dependency(self, lock_graph: dict):
        """A dependency that disappears from the lockfile still affects the package that used it."""
        updated = deepcopy(lock_graph)
        updated["package"][1]["dependencies"] = []
        updated["package"] = [pkg for pkg in updated["package"] if pkg["name"] not in {"runtime", "transitive"}]
        assert lockfile_impact(lock_graph, updated) == LockfileImpact(["glow-engine"], ["glow-engine"])

    def test_dependency_on_another_workspace_member(self, lock_graph: dict):
        """Dependents of an affected workspace member are affected as well."""
        lock_graph["package"][2]["dependencies"] = [{"name": "engine"}]
        impact = lockfile_impact(lock_graph, bump(lock_graph, "transitive"))
        assert impact == LockfileImpact(["glow-engine", "saf-cli"], ["glow-engine", "saf-cli"])

    def test_only_requested_extras_of_dependencies_are_followed(self, lock_graph: dict):
        """An extra of a dependency matters only for packages that request that extra."""
        runtime = next(pkg for pkg in lock_graph["package"] if pkg["name"] == "runtime")
        runtime["optional-dependencies"] = {"feature": [{"name": "unrelated"}]}
        updated = bump(lock_graph, "unrelated")
        assert lockfile_impact(lock_graph, updated) == LockfileImpact([], [])

        lock_graph["package"][1]["dependencies"][0]["extra"] = ["feature"]
        updated["package"][1]["dependencies"][0]["extra"] = ["feature"]
        assert lockfile_impact(lock_graph, updated) == LockfileImpact(["glow-engine"], ["glow-engine"])

    def test_global_settings_and_missing_lockfile_select_everything(self, lock_graph: dict):
        """Changes that can affect any package, and a missing lockfile, select every package."""
        updated = deepcopy(lock_graph)
        updated["requires-python"] = ">=3.12"
        assert lockfile_impact(lock_graph, updated) == EVERYTHING
        assert lockfile_impact(None, lock_graph) == EVERYTHING
        assert lockfile_impact(lock_graph, None) == EVERYTHING

    def test_workspace_member_list_alone_is_ignored(self, lock_graph: dict):
        """The manifest member list is derived from the workspace and is not a global setting."""
        updated = deepcopy(lock_graph)
        updated["manifest"]["members"].append("another")
        assert lockfile_impact(lock_graph, updated) == LockfileImpact([], [])


@pytest.fixture(scope="module")
def real_lock() -> dict:
    """Parse the repository's own ``uv.lock``."""
    return tomllib.loads((Path(__file__).parents[3] / "uv.lock").read_text(encoding="utf-8"))


class TestRealLockfile:
    """Check the selection constants against the repository's own ``uv.lock``."""

    def test_unchanged_lockfile_affects_nothing(self, real_lock: dict):
        assert lockfile_impact(real_lock, deepcopy(real_lock)) == LockfileImpact([], [])

    def test_every_saf_package_is_a_workspace_member(self, real_lock: dict):
        editable = {pkg["source"]["editable"] for pkg in real_lock["package"] if "editable" in pkg["source"]}
        assert {f"packages/{pkg}" for pkg in SAF_PACKAGES} <= editable

    def test_selection_groups_match_the_workspace_groups(self, real_lock: dict):
        """Renaming or adding a test group must be reflected in the selection constants."""
        workspace = next(pkg for pkg in real_lock["package"] if pkg["source"] == {"virtual": "."})
        groups = set(workspace["dev-dependencies"])
        mapped = {SHARED_TESTS_GROUP, *TESTS_GROUP_PER_PACKAGE.values(), *BUILD_GROUP_PER_PACKAGE.values()}

        assert mapped <= groups
        assert {group for group in groups if group.startswith("tests")} <= mapped
        assert set(TESTS_GROUP_PER_PACKAGE) | set(BUILD_GROUP_PER_PACKAGE) <= set(SAF_PACKAGES)

    def test_selection_groups_match_the_moon_tasks(self):
        """Each package's mapped groups are exactly the ones its Moon tasks pass to ``uv --group``."""
        repository_root = Path(__file__).parents[3]
        shared = moon_groups(repository_root / ".moon" / "tasks" / "all.yml")
        assert shared == {SHARED_TESTS_GROUP}

        for package in SAF_PACKAGES:
            moon_file = repository_root / "packages" / package / "moon.yml"
            used = moon_groups(moon_file) - shared if moon_file.is_file() else set()
            mapped = {TESTS_GROUP_PER_PACKAGE.get(package), BUILD_GROUP_PER_PACKAGE.get(package)} - {None}
            assert used == mapped, package

    def test_every_pytest_package_can_select_tests(self, real_lock: dict):
        """Pytest plugins load automatically, so one that only ignored groups reach would go unnoticed."""
        pytest_packages = sorted({pkg["name"] for pkg in real_lock["package"] if "pytest" in pkg["name"]})
        assert pytest_packages
        unnoticed = [name for name in pytest_packages if not lockfile_impact(real_lock, bump(real_lock, name)).tests]
        assert unnoticed == []


def moon_groups(moon_file: Path) -> set[str]:
    """Return the dependency groups passed as ``--group`` arguments in a Moon configuration file."""
    text = moon_file.read_text(encoding="utf-8")
    return set(re.findall(r"""-\s*["']--group["']\s*\n\s*-\s*["']([^"']+)["']""", text)) | set(
        re.findall(r"--group[= ]([\w.-]+)", text)
    )


@pytest.fixture
def git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Run git in a fresh repository that is also the working directory."""

    def run(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    run("init")
    run("config", "user.email", "test@example.com")
    run("config", "user.name", "Test")
    run("config", "commit.gpgsign", "false")
    monkeypatch.chdir(tmp_path)
    return run


def lock_text(runtime: str = "1", pytest_version: str = "1") -> str:
    """Build a minimal lockfile with a runtime dependency and a shared tests dependency."""
    return (
        "version = 1\n"
        "[[package]]\n"
        'name = "workspace"\nversion = "0.0.0"\nsource = { virtual = "." }\n'
        "[package.dev-dependencies]\n"
        'tests = [{ name = "pytest" }]\n'
        "[[package]]\n"
        'name = "engine"\nsource = { editable = "packages/glow-engine" }\n'
        'dependencies = [{ name = "runtime" }]\n'
        "[[package]]\n"
        'name = "cli"\nsource = { editable = "packages/saf-cli" }\n'
        "[[package]]\n"
        f'name = "runtime"\nversion = "{runtime}"\n'
        "[[package]]\n"
        f'name = "pytest"\nversion = "{pytest_version}"\n'
    )


def commit_lock(git, text: str, message: str) -> str:
    """Commit a lockfile in the current repository and return the commit SHA."""
    lock = Path(git("rev-parse", "--show-toplevel")) / "uv.lock"
    lock.write_text(text, encoding="utf-8")
    git("add", "uv.lock")
    git("commit", "-m", message)
    return git("rev-parse", "HEAD")


class TestGetLockfileImpact:
    """Test the git-based comparison of the lockfile of a pull request."""

    def test_comparison_uses_the_merge_base(self, git, github_env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch):
        """Lockfile changes made on the base branch after the pull request branched are not attributed to it."""
        commit_lock(git, lock_text(), "initial")
        main = git("branch", "--show-current")
        git("switch", "-c", "feature")
        head = commit_lock(git, lock_text(runtime="2"), "bump a runtime dependency")
        git("switch", main)
        base = commit_lock(git, lock_text(pytest_version="2"), "bump a test dependency on the base branch")
        monkeypatch.setenv("BASE_SHA", base)
        monkeypatch.setenv("HEAD_SHA", head)

        assert get_lockfile_impact() == LockfileImpact(["glow-engine"], ["glow-engine"])
        assert "### lockfile_impact:" in read_summary(github_env[1])

    @pytest.mark.parametrize(
        ("changes", "packages"),
        [
            ({"runtime": "2"}, ["saf-cli", "glow-engine"]),
            ({"pytest_version": "2"}, ["saf-cli"]),
        ],
        ids=["runtime-dependency", "test-dependency"],
    )
    def test_matrices(
        self,
        git,
        github_env: tuple[Path, Path],
        monkeypatch: pytest.MonkeyPatch,
        changes: dict[str, str],
        packages: list[str],
    ):
        """Runtime changes extend both matrices; test-only changes extend the tests matrix alone."""
        base = commit_lock(git, lock_text(), "initial")
        head = commit_lock(git, lock_text(**changes), "update dependency")
        monkeypatch.setenv("BASE_SHA", base)
        monkeypatch.setenv("HEAD_SHA", head)
        monkeypatch.setenv("PR_CHANGES_JSON", json.dumps(["uv-lock", "saf-cli"]))

        pr_changes = get_pr_changes()
        impact = get_lockfile_impact()
        changed_packages = get_changed_packages(pr_changes, impact.runtime)
        get_tests_matrix_entries(pr_changes, changed_packages, impact.tests)
        outputs = parse_outputs(github_env[0])

        # pr_changes keeps describing path changes only, so it does not trigger unrelated jobs.
        assert pr_changes == ["uv-lock", "saf-cli"]
        assert [entry["library-name"] for entry in json.loads(outputs["packages_matrix"])["include"]] == packages
        tests_matrix = json.loads(outputs["tests_matrix"])["include"]
        assert {entry["library-name"] for entry in tests_matrix} == {"saf-cli", "glow-engine"}

    @pytest.mark.parametrize(
        ("base_sha", "head_sha"),
        [("", ""), ("not-a-sha", "also-not"), ("0" * 40, "1" * 40)],
        ids=["unset", "malformed", "unknown"],
    )
    def test_unusable_revisions_select_everything(
        self,
        git,
        github_env: tuple[Path, Path],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        base_sha: str,
        head_sha: str,
    ):
        """An analysis that cannot run must not stop the pipeline or hide a package."""
        monkeypatch.setenv("BASE_SHA", base_sha)
        monkeypatch.setenv("HEAD_SHA", head_sha)

        assert get_lockfile_impact() == EVERYTHING
        assert "::warning" in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("base_text", "head_text"),
        [
            ("not [valid toml", "still [not valid"),
            ('version = 1\n[[package]]\nversion = "1"\n', 'version = 1\n[[package]]\nversion = "2"\n'),
            ("version = 1\npackage = 3\n", "version = 1\npackage = 4\n"),
        ],
        ids=["not-toml", "package-without-name", "unexpected-type"],
    )
    def test_invalid_lockfile_selects_everything(
        self,
        git,
        github_env: tuple[Path, Path],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        base_text: str,
        head_text: str,
    ):
        """A lockfile that cannot be parsed or has an unexpected structure selects every package."""
        base = commit_lock(git, base_text, "initial")
        head = commit_lock(git, head_text, "update")
        monkeypatch.setenv("BASE_SHA", base)
        monkeypatch.setenv("HEAD_SHA", head)

        assert get_lockfile_impact() == EVERYTHING
        assert "::warning" in capsys.readouterr().out


class TestMatricesWithLockfileImpact:
    """Test how lockfile-affected packages are merged into the matrices."""

    def test_changed_packages_include_lockfile_packages_once(self, github_env: tuple[Path, Path]):
        result = get_changed_packages(["saf-cli", "uv-lock"], ["glow-engine", "saf-cli"])
        assert result == ["saf-cli", "glow-engine"]

    def test_tests_only_packages_are_tested_but_not_built(self, github_env: tuple[Path, Path]):
        output_file, _ = github_env
        changed = get_changed_packages(["saf-cli"])
        get_tests_matrix_entries(["saf-cli"], changed, ["glow-engine", "saf-cli"])

        outputs = parse_outputs(output_file)
        assert json.loads(outputs["packages_matrix"])["include"] == [{"library-name": "saf-cli"}]
        tests_matrix = json.loads(outputs["tests_matrix"])["include"]
        assert [entry["library-name"] for entry in tests_matrix] == ["saf-cli", "saf-cli", "glow-engine", "glow-engine"]

    def test_lockfile_never_selects_product_end_to_end_tests(self, github_env: tuple[Path, Path]):
        """Product tests need licensed products, so only path changes select them."""
        output_file, _ = github_env
        get_tests_matrix_entries(["uv-lock"], ["saf-product-manager"], ["saf-product-manager"])

        tests_matrix = json.loads(parse_outputs(output_file)["tests_matrix"])["include"]
        assert [entry["tests-groups-file-path"] for entry in tests_matrix] == [
            f"{TESTS_DEFINITIONS_DIR}/saf-product-manager.json",
        ]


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
