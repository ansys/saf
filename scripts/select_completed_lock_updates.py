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
# dependencies = ["packaging>=23.0", "requests>=2.32", "semver>=3.0,<4"]
# ///
"""Select complete alert fixes for a lockfile-update pull request."""

import argparse
from collections import defaultdict
import json
import operator
import os
from pathlib import Path
import re
import shutil
import subprocess

from packaging.version import Version
import retrieve_dependabot_alerts as alerts_api
import semver
import update_lock_files as updater


def outside_vulnerable_range(versions: list[str], affected: str, ecosystem: str) -> bool:
    comparisons = {
        "<": operator.lt,
        "<=": operator.le,
        ">": operator.gt,
        ">=": operator.ge,
        "=": operator.eq,
        "==": operator.eq,
    }
    parse = Version if ecosystem == "python" else semver.Version.parse
    alternatives = []
    for alternative in affected.split("||"):
        clauses = []
        for clause in alternative.split(","):
            match = re.fullmatch(r"\s*(<=|>=|==|=|<|>)\s*(\S+)\s*", clause)
            if not match:
                raise ValueError(f"unsupported vulnerable version range: {affected}")
            clauses.append((comparisons[match[1]], parse(match[2])))
        alternatives.append(clauses)
    return all(
        not any(all(compare(parse(version), bound) for compare, bound in clauses) for clauses in alternatives)
        for version in versions
    )


def alert_status(root: Path, path: str, ecosystem: str, alert: dict) -> str:
    vulnerability = alert["securityVulnerability"]
    patch = (vulnerability.get("firstPatchedVersion") or {}).get("identifier")
    try:
        versions = updater.lock_versions(root / path, vulnerability["package"]["name"])
        status = updater.patched_status(versions, patch, ecosystem) if patch else "no patch available"
        if status == "meets patch version" and not outside_vulnerable_range(
            versions, vulnerability["vulnerableVersionRange"], ecosystem
        ):
            status = "within vulnerable range"
        return status
    except (OSError, ValueError, KeyError) as exc:
        return f"unable to verify: {exc}"


def group_candidate_alerts(alerts: list[dict], candidates: set[str], ecosystem: str) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for alert in alerts:
        path = alerts_api._normalize_path(alert["vulnerableManifestPath"])
        if (
            path in candidates
            and alert["securityVulnerability"]["package"]["ecosystem"].upper() == updater.ECOSYSTEM[ecosystem]
        ):
            grouped[path].append(alert)
    return grouped


def warn_incomplete(path: str, results: list[tuple[dict, str]]) -> None:
    for alert, status in results:
        if status != "meets patch version":
            print(f"::warning::{path}: alert #{alert['number']}: {status}")
    print(f"::warning::{path}: excluding incomplete or unverified manifest")


def select_completed(
    root: Path, ecosystem: str, template: bool, alerts: list[dict], base: str, repository: str
) -> tuple[list[str], list[str], str]:
    git = shutil.which("git")
    if git is None:
        raise FileNotFoundError("git is required to select complete lockfile updates")

    def changed_paths(reference: str) -> set[str]:
        result = subprocess.run(
            [git, "diff", "--name-only", "-z", reference, "--"], cwd=root, check=True, capture_output=True
        )
        return {os.fsdecode(path) for path in result.stdout.split(b"\0") if path}

    changed = changed_paths(base)
    worktree_changes = changed_paths("HEAD")
    template_prefix = f"{alerts_api._COOKIECUTTER_LOCK_DIRECTORY}/"
    if template:
        candidates = {path for path in changed if path.startswith(template_prefix) and path.endswith("/uv.lock")}
        staging = {
            path
            for path in changed | worktree_changes
            if path.startswith(template_prefix) and path.endswith("/uv.lock")
        }
    else:
        tracked = updater.tracked_locks(root, ecosystem)
        candidates = changed & tracked
        staging = (changed | worktree_changes) & tracked

    grouped = group_candidate_alerts(alerts, candidates, ecosystem)

    completed = []
    lines = ["### Verified alert updates", ""]
    for path in sorted(candidates):
        manifest_alerts = grouped[path]
        results = [(alert, alert_status(root, path, ecosystem, alert)) for alert in manifest_alerts]
        if results and all(status == "meets patch version" for _, status in results):
            completed.append(path)
            lines.extend([f"#### `{path}`", ""])
            for alert, _ in results:
                package = alert["securityVulnerability"]["package"]["name"]
                patch = alert["securityVulnerability"]["firstPatchedVersion"]["identifier"]
                lines.append(f"- `{package}`: meets patch version `{patch}` (alert #{alert['number']})")
            lines.append("")
        else:
            warn_incomplete(path, results)
            subprocess.run(
                [git, "--literal-pathspecs", "restore", f"--source={base}", "--worktree", "--", path],
                cwd=root,
                check=True,
            )

    lines.extend(
        [
            "## Related Tickets",
            "<!--- Adding an issue with the keywords **related issue** will make the pull request to be referred "
            "automatically in the issue description.",
            " The link must be provided in one of the following formats:",
            "",
            " - Related Issue #<issue_number>",
            " - Related Issue ansys/<github_repo>#<issue_number>",
            " - Related Issue <full_issue_url>",
            "--->",
            "",
        ]
    )
    for path in completed:
        for alert in grouped[path]:
            lines.append(f"- Related Issue https://github.com/{repository}/security/dependabot/{alert['number']}")
    return completed, sorted(staging), "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ecosystem", choices=("python", "npm"), required=True)
    parser.add_argument("--template", action="store_true")
    parser.add_argument("--alerts", nargs="+", type=Path, required=True)
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--paths", type=Path, required=True)
    parser.add_argument("--staging-paths", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    alerts = [alert for path in args.alerts for alert in json.loads(path.read_text(encoding="utf-8"))]
    paths, staging, report = select_completed(
        Path.cwd(), args.ecosystem, args.template, alerts, args.base, args.repository
    )
    args.paths.write_text("".join(f"{path}\n" for path in paths), encoding="utf-8")
    args.staging_paths.write_text("".join(f"{path}\n" for path in staging), encoding="utf-8")
    args.report.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
