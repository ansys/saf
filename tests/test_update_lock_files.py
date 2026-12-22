# Copyright (C) 2026 ANSYS, Inc. and/or its affiliates.
# SPDX-License-Identifier: Apache-2.0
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
# dependencies = ["packaging>=23.0", "pytest>=9.0.3,<10", "requests>=2.32", "semver>=3.0,<4"]
# ///
"""Tests for alert-driven lockfile updates."""

from datetime import UTC, datetime
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import retrieve_dependabot_alerts as alerts_api
import select_completed_lock_updates as selector
import update_lock_files as updater


def alert(number: int, path: str, package: str, patch: str | None, ecosystem: str = "PIP") -> dict:
    return {
        "number": number,
        "vulnerableManifestPath": path,
        "securityVulnerability": {
            "severity": "HIGH",
            "vulnerableVersionRange": "< 2.0",
            "firstPatchedVersion": {"identifier": patch} if patch else None,
            "package": {"name": package, "ecosystem": ecosystem},
        },
    }


def test_select_alerts_only_tracked_non_template_ecosystem(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    template = f"{alerts_api._COOKIECUTTER_LOCK_DIRECTORY}/dash/uv.lock"

    def run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess:
        if "rev-parse" in command:
            return subprocess.CompletedProcess(command, 0, str(tmp_path))
        return subprocess.CompletedProcess(command, 0, f"uv.lock\0{template}\0package-lock.json\0".encode())

    monkeypatch.setattr(updater.subprocess, "run", run)
    locks = updater.tracked_locks(tmp_path, "python")
    selected = updater.select_alerts(
        [
            alert(1, "uv.lock", "requests", "2.0"),
            alert(2, template, "requests", "2.0"),
            alert(3, "untracked/uv.lock", "requests", "2.0"),
            alert(4, "package-lock.json", "@scope/pkg", "2.0.0", "NPM"),
        ],
        locks,
        "python",
    )
    assert [item["number"] for item in selected] == [1]


def test_update_scopes_packages_per_lock_and_reports_unpatched_and_blocked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for path in ("a/uv.lock", "b/uv.lock"):
        lock = tmp_path / path
        lock.parent.mkdir(parents=True)
        lock.write_text('[[package]]\nname = "requests"\nversion = "1.0"\n', encoding="utf-8")
    selected = [
        alert(1, "a/uv.lock", "requests", "2.0"),
        alert(2, "b/uv.lock", "other", None),
        alert(3, "b/uv.lock", "requests", "3.0"),
    ]
    input_file = tmp_path / "alerts.json"
    input_file.write_text(json.dumps(selected), encoding="utf-8")
    monkeypatch.setattr(updater, "tracked_locks", lambda *_args: {"a/uv.lock", "b/uv.lock"})
    calls = []

    def fake_update(lock: Path, package: str, ecosystem: str) -> str | None:
        calls.append((lock.relative_to(tmp_path).as_posix(), package, ecosystem))
        if lock.parent.name == "a":
            lock.write_text('[[package]]\nname = "requests"\nversion = "2.0"\n', encoding="utf-8")
            return None
        return "dependency constraint prevents update"

    monkeypatch.setattr(updater, "update_package", fake_update)
    report = tmp_path / "report.md"
    paths = tmp_path / "paths.txt"
    updater.update(tmp_path, "python", input_file, report, paths)
    assert calls == [("a/uv.lock", "requests", "python"), ("b/uv.lock", "requests", "python")]
    assert paths.read_text(encoding="utf-8") == "a/uv.lock\nb/uv.lock\n"
    content = report.read_text(encoding="utf-8")
    assert "Alert #1 (patch 2.0): meets patch version" in content
    assert "Alert #3 (patch 3.0): below patch version" in content
    assert "dependency constraint prevents update" in content
    assert "No patched version is available" in content
    assert "**Partial fix:** 1 alert(s)" in content


def test_fully_patched_update_has_no_partial_fix_marker(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_text('[[package]]\nname = "requests"\nversion = "2.0"\n', encoding="utf-8")
    input_file = tmp_path / "alerts.json"
    input_file.write_text(json.dumps([alert(1, "uv.lock", "requests", "2.0")]), encoding="utf-8")
    monkeypatch.setattr(updater, "tracked_locks", lambda *_args: {"uv.lock"})
    monkeypatch.setattr(updater, "update_package", lambda *_args: None)
    report = tmp_path / "report.md"
    updater.update(tmp_path, "python", input_file, report, tmp_path / "paths.txt")
    assert updater.PARTIAL_FIX_MARKER not in report.read_text(encoding="utf-8")


def test_manual_npm_update_runs_without_a_shell(tmp_path: Path) -> None:
    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": {}}), encoding="utf-8")
    calls = []
    updater.update_npm_locks(
        [tmp_path], ["a", "b"], run=lambda command, **kwargs: calls.append((command, kwargs))
    )
    command, kwargs = calls[0]
    assert command[1:] == ["update", "a", "b"]
    assert not kwargs.get("shell", False)

def test_npm_nested_versions_and_semver_prereleases(tmp_path: Path) -> None:
    lock = tmp_path / "package-lock.json"
    lock.write_text(
        json.dumps(
            {
                "packages": {
                    "node_modules/@scope/pkg": {"version": "2.0.0"},
                    "node_modules/parent/node_modules/@scope/pkg": {"version": "2.0.0-rc.1"},
                }
            }
        ),
        encoding="utf-8",
    )
    versions = updater.lock_versions(lock, "@scope/pkg")
    assert updater.patched_status(versions, "2.0.0", "npm") == "below patch version"
    assert updater.patched_status(versions, "2.0.0-rc.1", "npm") == "meets patch version"
    assert updater.patched_status(["not-semver"], "2.0.0", "npm").startswith("unable to compare")


def test_failed_update_restores_lock_and_checks_final_versions(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    initial = '[[package]]\nname = "a"\nversion = "1.0"\n[[package]]\nname = "b"\nversion = "1.0"\n'
    lock.write_text(initial, encoding="utf-8")
    input_file = tmp_path / "alerts.json"
    input_file.write_text(json.dumps([alert(1, "uv.lock", "a", "2.0"), alert(2, "uv.lock", "b", "2.0")]))
    monkeypatch.setattr(updater, "tracked_locks", lambda *_args: {"uv.lock"})

    def fake_update(target: Path, package: str, _ecosystem: str) -> str | None:
        if package == "a":
            target.write_text(initial.replace('version = "1.0"', 'version = "2.0"', 1), encoding="utf-8")
            return None
        target.write_text("invalid", encoding="utf-8")
        return "failed after writing"

    monkeypatch.setattr(updater, "update_package", fake_update)
    report = tmp_path / "report.md"
    updater.update(tmp_path, "python", input_file, report, tmp_path / "paths.txt")
    assert updater.lock_versions(lock, "a") == ["2.0"]
    assert updater.lock_versions(lock, "b") == ["1.0"]
    assert "failed after writing" in report.read_text(encoding="utf-8")


def test_report_checks_after_all_updates(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    initial = '[[package]]\nname = "a"\nversion = "1.0"\n[[package]]\nname = "b"\nversion = "1.0"\n'
    lock.write_text(initial, encoding="utf-8")
    input_file = tmp_path / "alerts.json"
    input_file.write_text(json.dumps([alert(1, "uv.lock", "a", "2.0"), alert(2, "uv.lock", "b", "2.0")]))
    monkeypatch.setattr(updater, "tracked_locks", lambda *_args: {"uv.lock"})

    def fake_update(target: Path, package: str, _ecosystem: str) -> None:
        content = initial.replace('version = "1.0"', 'version = "2.0"', 1 if package == "a" else 2)
        if package == "b":
            content = content.replace('version = "2.0"', 'version = "1.0"', 1)
        target.write_text(content, encoding="utf-8")

    monkeypatch.setattr(updater, "update_package", fake_update)
    report = tmp_path / "report.md"
    updater.update(tmp_path, "python", input_file, report, tmp_path / "paths.txt")
    assert "Alert #1 (patch 2.0): below patch version" in report.read_text(encoding="utf-8")
    assert "Alert #2 (patch 2.0): meets patch version" in report.read_text(encoding="utf-8")


def test_npm_update_passes_package_as_argument(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = []
    monkeypatch.setattr(updater.subprocess, "run", lambda command, **kwargs: calls.append((command, kwargs)))
    assert updater.update_package(tmp_path / "package-lock.json", "@scope/pkg", "npm") is None
    command, kwargs = calls[0]
    assert command[1:] == ["update", "--package-lock-only", "--ignore-scripts", "@scope/pkg"]
    assert not kwargs.get("shell", False)
    assert updater.update_package(tmp_path / "package-lock.json", "--unsafe", "npm") == "invalid package name"
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("lock_name", "function_name"), [("uv.lock", "update_uv_locks"), ("poetry.lock", "update_poetry_locks")]
)
def test_python_update_uses_existing_lock_updater(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, lock_name: str, function_name: str
) -> None:
    calls = []

    def fake_update(directories: list[Path], packages: list[str], *, one_by_one: bool) -> list:
        calls.append((directories, packages, one_by_one))
        return [updater.LockFileUpdate(tmp_path / lock_name, [updater.PackageUpdate("requests", "1.0", "2.0")])]

    monkeypatch.setattr(updater, function_name, fake_update)
    assert updater.update_package(tmp_path / lock_name, "requests", "python") is None
    assert calls == [([tmp_path], ["requests"], True)]


def test_dependabot_option_retrieves_before_updating(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = []
    monkeypatch.setattr(updater, "retrieve", lambda *args: calls.append(("retrieve", args)))
    monkeypatch.setattr(updater, "update", lambda *args: calls.append(("update", args)))
    assert updater.main(["--dependabot", "--npm", "--root-dir", str(tmp_path), "--repository", "owner/repo"]) == 0
    assert [call[0] for call in calls] == ["retrieve", "update"]
    assert calls[0][1][1:3] == ("npm", "owner/repo")
    assert calls[0][1][3] == calls[1][1][2]


def test_dependabot_mode_from_alerts_to_targeted_report(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    lock = tmp_path / "uv.lock"
    lock.write_text('[[package]]\nname = "requests"\nversion = "1.0"\n', encoding="utf-8")
    subprocess.run(["git", "add", "uv.lock"], cwd=tmp_path, check=True)
    monkeypatch.setattr(alerts_api, "_get_github_token", lambda: "token")
    monkeypatch.setattr(
        alerts_api,
        "_list_alerts",
        lambda *_args: [
            alert(1, "uv.lock", "requests", "2.0"),
            alert(2, "untracked/uv.lock", "other", "2.0"),
        ],
    )

    def fake_update(target: Path, package: str, ecosystem: str) -> None:
        assert (target, package, ecosystem) == (lock, "requests", "python")
        target.write_text('[[package]]\nname = "requests"\nversion = "2.0"\n', encoding="utf-8")

    monkeypatch.setattr(updater, "update_package", fake_update)
    assert updater.main(["--dependabot", "--root-dir", str(tmp_path)]) == 0
    dist = tmp_path / "dist"
    assert [item["number"] for item in json.loads((dist / "dependabot-alerts-python.json").read_text())] == [1]
    assert "Alert #1 (patch 2.0): meets patch version" in (dist / "lock-update-python.md").read_text()
    assert (dist / "lock-paths-python.txt").read_text() == "uv.lock\n"


def test_normal_mode_still_requires_packages() -> None:
    with pytest.raises(SystemExit):
        updater.main([])


@pytest.mark.parametrize(
    "arguments",
    [
        ["--dependabot", "--created-within-hours", "0"],
        ["--dependabot", "--created-within-hours", "-1"],
        ["requests", "--created-within-hours", "24"],
    ],
)
def test_creation_window_requires_dependabot_and_positive_hours(arguments: list[str]) -> None:
    with pytest.raises(SystemExit):
        updater.main(arguments)


def test_dependabot_creation_window_filters_before_updating(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    lock = tmp_path / "uv.lock"
    lock.write_text('[[package]]\nname = "recent"\nversion = "1.0"\n', encoding="utf-8")
    subprocess.run(["git", "add", "uv.lock"], cwd=tmp_path, check=True)
    monkeypatch.setattr(alerts_api, "_get_github_token", lambda: "token")
    monkeypatch.setattr(
        alerts_api,
        "_list_alerts",
        lambda *_args: [
            {**alert(1, "uv.lock", "recent", "2.0"), "createdAt": datetime.now(UTC).isoformat()},
            {**alert(2, "uv.lock", "old", "2.0"), "createdAt": "2000-01-01T00:00:00Z"},
        ],
    )
    calls = []
    monkeypatch.setattr(updater, "update_package", lambda target, package, ecosystem: calls.append(package))

    assert updater.main(["--dependabot", "--created-within-hours", "24", "--root-dir", str(tmp_path)]) == 0
    assert calls == ["recent"]
    dist = tmp_path / "dist"
    assert [item["number"] for item in json.loads((dist / "dependabot-alerts-python.json").read_text())] == [1]
    assert "created within 24 hours" in (dist / "dependabot-alerts-python.md").read_text(encoding="utf-8")


def _init_lock_repository(root: Path, locks: dict[str, str]) -> None:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for path, content in locks.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "base"],
        cwd=root,
        check=True,
    )
    subprocess.run(["git", "tag", "base"], cwd=root, check=True)


def test_select_complete_manifests_excludes_partial_and_unrelated_changes(tmp_path: Path) -> None:
    old = '[[package]]\nname = "a"\nversion = "1.0"\n'
    new = old.replace("1.0", "2.0")
    _init_lock_repository(tmp_path, {f"{name}/uv.lock": old for name in ("complete", "partial", "unrelated")})
    for name in ("complete", "partial", "unrelated"):
        (tmp_path / name / "uv.lock").write_text(new, encoding="utf-8")
    alerts = [
        alert(1, "complete/uv.lock", "a", "2.0"),
        alert(2, "partial/uv.lock", "a", "2.0"),
        alert(3, "partial/uv.lock", "a", None),
    ]

    completed, staging, report = selector.select_completed(tmp_path, "python", False, alerts, "base", "owner/repo")

    assert completed == ["complete/uv.lock"]
    assert staging == ["complete/uv.lock", "partial/uv.lock", "unrelated/uv.lock"]
    assert (tmp_path / "complete" / "uv.lock").read_text() == new
    assert (tmp_path / "partial" / "uv.lock").read_text() == old
    assert (tmp_path / "unrelated" / "uv.lock").read_text() == old
    assert "/security/dependabot/1" in report
    assert "/security/dependabot/2" not in report
    assert "/security/dependabot/3" not in report


def test_select_no_complete_manifest_and_nested_npm_versions(tmp_path: Path) -> None:
    old = json.dumps({"packages": {"node_modules/a": {"version": "1.0.0"}}})
    new = json.dumps(
        {"packages": {"node_modules/a": {"version": "2.0.0"}, "node_modules/b/node_modules/a": {"version": "1.0.0"}}}
    )
    _init_lock_repository(tmp_path, {"package-lock.json": old})
    (tmp_path / "package-lock.json").write_text(new, encoding="utf-8")
    completed, _, report = selector.select_completed(
        tmp_path, "npm", False, [alert(4, "package-lock.json", "a", "2.0.0", "NPM")], "base", "owner/repo"
    )
    assert completed == []
    assert (tmp_path / "package-lock.json").read_text() == old
    assert "/security/dependabot/4" not in report


def test_select_rejects_later_vulnerable_range(tmp_path: Path) -> None:
    old = '[[package]]\nname = "a"\nversion = "1.0"\n'
    _init_lock_repository(tmp_path, {"uv.lock": old})
    (tmp_path / "uv.lock").write_text(old.replace("1.0", "3.1"), encoding="utf-8")
    advisory = alert(7, "uv.lock", "a", "2.0")
    advisory["securityVulnerability"]["vulnerableVersionRange"] = "< 2.0 || >= 3.0, < 3.2"
    completed, _, report = selector.select_completed(tmp_path, "python", False, [advisory], "base", "owner/repo")
    assert completed == []
    assert (tmp_path / "uv.lock").read_text() == old
    assert "/security/dependabot/7" not in report


def test_select_template_rechecks_committed_branch_updates(tmp_path: Path) -> None:
    prefix = alerts_api._COOKIECUTTER_LOCK_DIRECTORY
    complete = f"{prefix}/dash/uv.lock"
    partial = f"{prefix}/no_ui/uv.lock"
    old = '[[package]]\nname = "a"\nversion = "1.0"\n'
    new = old.replace("1.0", "2.0")
    _init_lock_repository(tmp_path, {complete: old, partial: old})
    for path in (complete, partial):
        (tmp_path / path).write_text(new, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "updates"],
        cwd=tmp_path,
        check=True,
    )
    completed, staging, report = selector.select_completed(
        tmp_path,
        "python",
        True,
        [alert(5, complete, "a", "2.0"), alert(6, partial, "a", "3.0")],
        "base",
        "owner/repo",
    )
    assert completed == [complete]
    assert partial in staging
    assert (tmp_path / partial).read_text() == old
    assert "/security/dependabot/5" in report
    assert "/security/dependabot/6" not in report
    subprocess.run(["git", "--literal-pathspecs", "add", "--", *staging], cwd=tmp_path, check=True)
    staged = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "-z"], cwd=tmp_path, check=True, capture_output=True
    )
    assert staged.stdout.decode().split("\0") == [partial, ""]
