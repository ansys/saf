"""Write the SAF install, build, and launch benchmark report in Markdown.

The report can be regenerated from an existing result directory, for example
after merging Windows and Linux results into one tree::

    python report.py results/20261124T160000Z

``--variation`` reads several sessions and prints how much the times vary
between runs and between sessions (for presentations, not for the report)::

    python report.py --variation results/A results/B results/C
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable
import json
from pathlib import Path
import re
import statistics
from typing import Any

from stage_phases import STAGE_PHASES, read_stage_log, split_phases

STAGE_ORDER = {"install": 0, "build": 1, "launch": 2}
SIZE_ORDER = {"small": 0, "medium": 1, "large": 2}
NETWORK_ORDER = {None: 0, "online": 1, "offline": 2}
OS_ORDER = {"Windows": 0, "Linux": 1}
BACKEND_LABELS = {"poetry": "Poetry", "uv": "UV"}
STAGE_DESCRIPTIONS = {
    "install": "`saf install` on a fresh copy of the solution (dev).",
    "build": "`saf build` after an un-timed `saf install` (dev).",
    "launch": "Unattended installer run: `<installer> --no-ui --installation-directory <dir>` (prod).",
}
CACHE_DESCRIPTIONS = {
    "cold": "cold: every run starts with empty package caches and downloads everything",
    "warm": "warm: every run first fills its own package caches with an un-timed `saf install`; the timed "
    "`saf install` finds every package in them",
    "user caches": "the user's own package caches (not reproducible)",
}
# Phases per stage: (result key, column label, meaning). They add up to the stage time.
PHASES: dict[str, tuple[tuple[str, str, str], ...]] = {
    "install": (
        ("install_startup_seconds", "Startup", "SAF CLI start and checks, until the first setup step"),
        ("install_venv_seconds", "Create venv", "create the solution's `.venv` (Poetry only; `uv sync` creates it)"),
        ("install_tool_seconds", "Install Poetry", "install Poetry into its own environment with pip (Poetry only)"),
        ("install_packages_seconds", "Install packages", "download and install the solution's dependencies"),
        ("install_dotnet_seconds", "Dotnet", "install .NET dependencies, when the solution needs them"),
        ("install_preload_seconds", "Preload", "first import of the solution package"),
    ),
    "build": (
        ("build_prepare_seconds", "Prepare", "SAF CLI start, solution metadata, version file, assets"),
        ("build_python_seconds", "Python", "download and extract the Python interpreter for the installer"),
        ("build_environment_seconds", "Build environment", "create the build environment and install build tools"),
        ("build_wheel_seconds", "Solution wheel", "build the solution's wheel"),
        ("build_dependencies_seconds", "Dependencies", "stage the dependencies (offline: download every package)"),
        ("build_installer_seconds", "Package installer", "compress and build the installer executable (PyInstaller)"),
    ),
    "launch": (
        ("startup_seconds", "Startup", "from starting the installer until its own logic runs (unpacking, checks)"),
        ("setup_seconds", "Deploy + dependencies", "copy the solution and install its packages"),
        ("preload_seconds", "Preload", "first start of the installed solution"),
    ),
}

CaseKey = tuple[str, str, str, str | None]


def seconds(value: Any) -> str:
    """Format an optional duration (two decimals below 10 s to keep short stages readable)."""
    if value is None:
        return "-"
    number = float(value)
    return f"{number:.2f}" if abs(number) < 10 else f"{number:.1f}"


def case_key(record: dict[str, Any]) -> CaseKey:
    """Return the case identity shared by Poetry and UV."""
    return (str(record["stage"]), str(record["os"]), str(record["size"]), record.get("network"))


def sort_key(key: CaseKey) -> tuple[int, int, int, int]:
    """Order cases by stage, OS, size, and network."""
    stage, os_name, size, network = key
    return (
        STAGE_ORDER.get(stage, 9),
        OS_ORDER.get(os_name, 9),
        SIZE_ORDER.get(size, 9),
        NETWORK_ORDER.get(network, 9),
    )


def passed_values(records: Iterable[dict[str, Any]], field: str = "stage_seconds") -> list[float]:
    """Return a field's values from passed runs."""
    return [
        float(record[field])
        for record in records
        if record.get("status") == "passed" and record.get(field) is not None
    ]


def summary(values: list[float]) -> dict[str, float | None]:
    """Return median, mean, standard deviation, min, and max.

    The report uses the median: a run can be much slower than the others (busy
    machine, stalled download) but never much faster, so a few slow runs pull
    the mean up while the median stays on the typical run.
    """
    if not values:
        return {"median": None, "mean": None, "stdev": None, "min": None, "max": None}
    return {
        "median": statistics.median(values),
        "mean": statistics.fmean(values),
        "stdev": statistics.stdev(values) if len(values) > 1 else 0.0,
        "min": min(values),
        "max": max(values),
    }


def winner(poetry: float | None, uv: float | None) -> str:
    """Describe which backend was faster and by how much (within 1% is a tie)."""
    if poetry is None or uv is None:
        return "-"
    slower = max(poetry, uv)
    difference = abs(poetry - uv)
    if slower <= 0 or difference / slower < 0.01:
        return "tie"
    name = "UV" if uv < poetry else "Poetry"
    return f"**{name}** by {seconds(difference)} s ({difference / slower * 100:.1f}%)"


def legend(entries: list[tuple[str, str]]) -> list[str]:
    """Return a short list explaining table columns, placed right under the table."""
    return [*(f"- **{name}**: {meaning}" for name, meaning in entries), ""]


COMPARISON_LEGEND = [
    ("Poetry, UV", "median time of the timed command over the passed runs, in seconds, with the fastest and "
     "slowest run in brackets; a slowest run far from the median is a disturbed run"),
    ("Faster", "the backend with the lower median, how much faster, and by what share of the slower one"),
    ("Passed", "passed runs / runs, for Poetry then UV; failed runs are listed under Failures"),
]
ENVIRONMENT_LEGEND = [
    ("Platform, Python", "operating system and Python running the benchmark worker"),
    ("SAF CLI, Poetry, UV", "versions used by the runs on that OS; set them with `poetry_version` and `uv_version` "
     "in the configuration to compare versions"),
]


def present_phases(stage: str, records: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """Return the stage's phases that at least one record has (for example Linux-only steps)."""
    return [phase for phase in PHASES.get(stage, ()) if any(record.get(phase[0]) is not None for record in records)]


def median_and_range(records: list[dict[str, Any]]) -> str:
    """Return ``median (fastest–slowest)`` of the passed runs."""
    values = passed_values(records)
    if not values:
        return "-"
    stats = summary(values)
    text = seconds(stats["median"])
    if len(values) > 1:
        text += f" ({seconds(stats['min'])}–{seconds(stats['max'])})"
    return text


def passed_count(records: list[dict[str, Any]]) -> str:
    """Return ``passed/runs`` for one backend of a case."""
    return f"{len(passed_values(records))}/{len(records)}" if records else "-"


def case_columns(key: CaseKey, show_network: bool) -> str:
    """Return the OS, Size, and (when the stage has one) Network cells of a case."""
    return f"| {key[1]} | {key[2]} |" + (f" {key[3] or '-'} |" if show_network else "")


def comparison_section(groups: dict[CaseKey, dict[str, list[dict[str, Any]]]]) -> list[str]:
    """Return the Poetry versus UV summary table for every stage."""
    lines = ["## Poetry versus UV", ""]
    for stage in sorted({key[0] for key in groups}, key=lambda name: STAGE_ORDER.get(name, 9)):
        keys = sorted((key for key in groups if key[0] == stage), key=sort_key)
        # install has no online/offline variant, so it gets no Network column.
        show_network = any(key[3] for key in keys)
        network_header, network_rule = (" Network |", "---|") if show_network else ("", "")
        lines.extend(
            [
                f"### {stage}",
                "",
                STAGE_DESCRIPTIONS.get(stage, ""),
                "",
                f"| OS | Size |{network_header} Poetry (s) | UV (s) | Faster | Passed |",
                f"|---|---|{network_rule}---:|---:|---|---|",
            ],
        )
        for key in keys:
            by_backend = groups[key]
            poetry_records, uv_records = by_backend.get("poetry", []), by_backend.get("uv", [])
            poetry_median = summary(passed_values(poetry_records))["median"]
            uv_median = summary(passed_values(uv_records))["median"]
            lines.append(
                f"{case_columns(key, show_network)} {median_and_range(poetry_records)} | "
                f"{median_and_range(uv_records)} | {winner(poetry_median, uv_median)} | "
                f"{passed_count(poetry_records)}, {passed_count(uv_records)} |",
            )
        lines.append("")
    if groups:
        lines.extend(legend(COMPARISON_LEGEND))
    return lines


def phases_section(groups: dict[CaseKey, dict[str, list[dict[str, Any]]]]) -> list[str]:
    """Return the median time of each phase, per stage, case and backend."""
    lines = [
        "## Phases (median)",
        "",
        "Where the time of each stage goes. Each column is the median over the passed runs, so the phases add "
        "up to about the total, not exactly.",
        "",
    ]
    for stage in sorted({key[0] for key in groups}, key=lambda name: STAGE_ORDER.get(name, 9)):
        keys = sorted((key for key in groups if key[0] == stage), key=sort_key)
        stage_records = [record for key in keys for records in groups[key].values() for record in records]
        phases = present_phases(stage, stage_records)
        if not phases:
            continue
        show_network = any(key[3] for key in keys)
        network_header, network_rule = (" Network |", "---|") if show_network else ("", "")
        header = " | ".join(f"{label} (s)" for _, label, _ in phases)
        lines.extend(
            [
                f"### {stage}",
                "",
                f"| OS | Size |{network_header} Backend | {header} | Total (s) |",
                f"|---|---|{network_rule}---|" + "---:|" * (len(phases) + 1),
            ],
        )
        for key in keys:
            for backend in ("poetry", "uv"):
                records = groups[key].get(backend, [])
                if not records:
                    continue
                cells = " | ".join(
                    seconds(summary(passed_values(records, field))["median"]) for field, _, _ in phases
                )
                lines.append(
                    f"{case_columns(key, show_network)} {BACKEND_LABELS.get(backend, backend)} | "
                    f"{cells} | {seconds(summary(passed_values(records))['median'])} |",
                )
        lines.append("")
        lines.extend(legend([(label, meaning) for _, label, meaning in phases]))
    return lines


def failures_section(records: list[dict[str, Any]]) -> list[str]:
    """Return a list of failures with log locations."""
    failures = [record for record in records if record.get("status") != "passed"]
    if not failures:
        return []
    lines = ["## Failures", ""]
    for record in failures:
        lines.extend(
            [
                f"### `{record['label']}`",
                "",
                f"- Error: {record.get('error') or 'unknown'}",
                f"- Logs: `{record['label']}/stage.log`, `preparation.log`, `worker.log`",
                "",
            ],
        )
    return lines


def tools_section(records: list[dict[str, Any]]) -> list[str]:
    """Return the tool versions observed per OS (Poetry comes from the Poetry runs)."""
    seen: dict[str, dict[str, str]] = {}
    for record in records:
        tools = record.get("tools")
        if isinstance(tools, dict):
            merged = seen.setdefault(str(record.get("os")), {})
            for key, value in tools.items():
                merged.setdefault(str(key), str(value))
    if not seen:
        return []
    lines = [
        "## Environment",
        "",
        "| OS | Platform | Python | SAF CLI | Poetry | UV |",
        "|---|---|---|---|---|---|",
    ]
    for os_name, tools in sorted(seen.items(), key=lambda item: OS_ORDER.get(item[0], 9)):
        lines.append(
            f"| {os_name} | {tools.get('platform', '-')} | {tools.get('python', '-')} | "
            f"{tools.get('saf', '-')} | {tools.get('poetry', '-')} | {tools.get('uv', '-')} |",
        )
    lines.append("")
    lines.extend(legend(ENVIRONMENT_LEGEND))
    return lines


def cache_mode(settings: dict[str, Any]) -> str:
    """Return the session's cache mode (older sessions stored only ``cold_cache``)."""
    if settings.get("cache"):
        return str(settings["cache"])
    return "cold" if settings.get("cold_cache", True) else "user caches"


def write_reports(
    output_root: Path,
    records: list[dict[str, Any]],
    planned: int,
    settings: dict[str, Any],
) -> Path:
    """Write ``report.md`` and ``results.json`` for the benchmark session.

    The report keeps only what compares the backends; every measurement of every
    run (per-run phases, sizes, attempts) stays in ``results.json`` and each
    run's ``result.json``.
    """
    groups: dict[CaseKey, dict[str, list[dict[str, Any]]]] = {}
    for record in records:
        groups.setdefault(case_key(record), {}).setdefault(str(record["backend"]), []).append(record)

    passed = sum(record.get("status") == "passed" for record in records)
    retried = sum(int(record.get("attempts", 1)) > 1 for record in records)
    mode = cache_mode(settings)
    lines = [
        "# SAF install, build, and launch benchmark: Poetry versus UV",
        "",
        f"- Command: `{settings.get('command', '-')}`",
        f"- Host: {settings.get('host', '-')} ({settings.get('host_os', '-')}); "
        f"started {settings.get('started', '-')}, finished {settings.get('finished', '-')}",
        f"- Package caches: {CACHE_DESCRIPTIONS.get(mode, mode)}",
        f"- Runs: {passed} passed, {len(records) - passed} failed, {planned} planned "
        f"({settings.get('runs_per_case', '-')} per case"
        + (f"; {retried} retried after a network error" if retried else "")
        + ")",
        "",
    ]
    lines.extend(comparison_section(groups))
    lines.extend(phases_section(groups))
    lines.extend(tools_section(records))
    lines.extend(failures_section(records))

    report_file = output_root / "report.md"
    report_file.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    (output_root / "results.json").write_text(
        json.dumps({"settings": settings, "planned": planned, "records": records}, indent=2) + "\n",
        encoding="utf-8",
    )
    return report_file


def add_missing_phases(record: dict[str, Any], run_directory: Path) -> None:
    """Fill install/build phases from ``stage.log`` for results recorded before phases were stored."""
    stage = str(record.get("stage"))
    if stage not in STAGE_PHASES or record.get("status") != "passed" or record.get("stage_seconds") is None:
        return
    if any(record.get(key) is not None for key, _ in STAGE_PHASES[stage]):
        return
    log = run_directory / "stage.log"
    if log.is_file():
        record.update(split_phases(stage, read_stage_log(log), float(record["stage_seconds"])))


def collect_records(root: Path) -> list[dict[str, Any]]:
    """Read every run's own ``result.json`` below ``root``.

    Results archived in ``previousN/`` (``--rerun-failed``) or ``attemptN/``
    (network retries) are skipped: they describe superseded tries of the same run.
    """
    records: list[dict[str, Any]] = []
    archive_folder = re.compile(r"^(previous|attempt)\d+$")
    for path in sorted(root.rglob("result.json")):
        if any(archive_folder.match(part) for part in path.relative_to(root).parts[:-1]):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "label" in data and "backend" in data:
            add_missing_phases(data, path.parent)
            records.append(data)
    return records


def session_records(root: Path) -> tuple[str, list[dict[str, Any]]]:
    """Return a session's cache mode and its passed runs."""
    settings_file = root / "results.json"
    settings = json.loads(settings_file.read_text(encoding="utf-8")).get("settings", {}) if settings_file.is_file() else {}
    passed = [record for record in collect_records(root) if record.get("status") == "passed"]
    return cache_mode(settings), [record for record in passed if record.get("stage_seconds") is not None]


def case_label(stage: str, size: str, network: str | None, backend: str) -> str:
    """Return a short readable case name, e.g. ``install small, Poetry``."""
    parts = [stage, size] + ([network] if network else [])
    return f"{' '.join(parts)}, {BACKEND_LABELS.get(backend, backend)}"


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    """Return a plain-text table with aligned columns (first column left, the others right)."""
    widths = [max(len(str(cell)) for cell in column) for column in zip(header, *rows)]

    def line(cells: list[str]) -> str:
        first, *others = cells
        return "  " + str(first).ljust(widths[0]) + "".join(
            "   " + str(cell).rjust(width) for cell, width in zip(others, widths[1:])
        )

    return [line(header), "  " + "-" * (sum(widths) + 3 * (len(widths) - 1)), *(line(row) for row in rows)]


def variation(roots: list[Path]) -> str:
    """Return, in plain text, how stable the times are and what a warm cache saves.

    1. Between runs of a session: median and standard deviation of each case.
    2. Between sessions (other days): highest minus lowest session median of the
       same case and cache mode. Medians, so one disturbed run does not make a
       whole session look different.
    3. Warm vs cold cache: median of all cold runs minus median of all warm runs
       of the same install case.
    """
    # (cache, stage, os, size, network, backend) -> session -> stage times
    cases: dict[tuple[str, ...], dict[str, list[float]]] = {}
    for root in roots:
        mode, records = session_records(root)
        for record in records:
            key = (mode, *case_key(record), str(record["backend"]))
            cases.setdefault(key, {}).setdefault(root.name, []).append(float(record["stage_seconds"]))

    def order(key: tuple[str, ...]) -> tuple[Any, ...]:
        mode, stage, os_name, size, network, backend = key
        return (mode != "cold", *sort_key((stage, os_name, size, network)), backend)

    lines = [f"Sessions: {', '.join(root.name for root in roots)}", ""]
    run_spreads: list[float] = []
    day_spreads: list[float] = []

    rows = []
    for key in sorted(cases, key=order):
        mode, stage, _os, size, network, backend = key
        values = [value for times in cases[key].values() for value in times]
        per_session = [times for times in cases[key].values() if len(times) > 1]
        if not per_session:
            continue
        spread = statistics.median(statistics.stdev(times) / statistics.fmean(times) for times in per_session)
        run_spreads.append(spread)
        rows.append(
            [
                f"{case_label(stage, size, network, backend)} ({mode})",
                f"{statistics.median(values):.1f} s",
                f"+/- {spread * statistics.median(values):.1f} s",
                f"+/- {spread * 100:.0f}%",
                str(len(values)),
            ],
        )
    lines += ["1. How much runs vary within a session", ""]
    lines += table(["Case", "Typical time", "Varies by", "", "Runs"], rows) if rows else ["  (needs at least 2 runs per case)"]
    lines.append("")

    rows = []
    for key in sorted(cases, key=order):
        sessions = cases[key]
        if len(sessions) < 2:
            continue
        mode, stage, _os, size, network, backend = key
        medians = [statistics.median(times) for times in sessions.values()]
        difference = max(medians) - min(medians)
        day_spreads.append(difference / statistics.fmean(medians))
        rows.append(
            [
                f"{case_label(stage, size, network, backend)} ({mode})",
                f"{min(medians):.1f} to {max(medians):.1f} s",
                f"{difference:.1f} s",
                f"{difference / statistics.fmean(medians) * 100:.0f}%",
                str(len(sessions)),
            ],
        )
    lines += ["2. How much the same case changes between sessions (other days)", ""]
    lines += (
        table(["Case", "Session medians", "Difference", "", "Sessions"], rows)
        if rows
        else ["  Not available: give at least two sessions with the same cases and the same cache mode."]
    )
    lines.append("")

    rows = []
    savings: list[tuple[str, float]] = []
    for key in sorted(cases, key=order):
        mode, stage, os_name, size, network, backend = key
        warm = cases.get(("warm", stage, os_name, size, network, backend))
        if mode != "cold" or not warm:
            continue
        cold_median = statistics.median(value for times in cases[key].values() for value in times)
        warm_median = statistics.median(value for times in warm.values() for value in times)
        saved = (cold_median - warm_median) / cold_median
        savings.append((BACKEND_LABELS.get(backend, backend), saved))
        rows.append(
            [
                case_label(stage, size, network, backend),
                f"{cold_median:.1f} s",
                f"{warm_median:.1f} s",
                f"{cold_median - warm_median:.1f} s",
                f"{saved * 100:.0f}% faster",
            ],
        )
    if rows:
        lines += ["3. What a warm package cache saves (packages already downloaded)", ""]
        lines += table(["Case", "Cold", "Warm", "Saved", ""], rows)
        lines.append("")

    summary_lines = []
    if run_spreads:
        summary_lines.append(f"- Run to run, times vary by about +/-{statistics.median(run_spreads) * 100:.0f}%.")
    if day_spreads:
        summary_lines.append(
            f"- On another day, the same case is typically {statistics.median(day_spreads) * 100:.0f}% different "
            f"(at most {max(day_spreads) * 100:.0f}%), with the internet connection and the machine load.",
        )
    for backend in ("Poetry", "UV"):
        values = [saved for name, saved in savings if name == backend]
        if values:
            low, high = min(values) * 100, max(values) * 100
            amount = f"{low:.0f}%" if round(low) == round(high) else f"{low:.0f} to {high:.0f}%"
            summary_lines.append(f"- With a warm package cache, `saf install` is {amount} faster with {backend}.")
    if summary_lines:
        lines += ["Summary for presentations:", "", *summary_lines, ""]
    lines.append("Use only sessions that ran alone on the machine; a disturbed session makes the numbers larger.")
    return "\n".join(lines)


def main() -> int:
    """Regenerate a report from an existing result directory, or summarise variation across sessions."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("result_directory", type=Path, nargs="+", help="Result directory containing run folders.")
    parser.add_argument(
        "--variation",
        action="store_true",
        help="Print the run-to-run and session-to-session variation of the given sessions (for presentations).",
    )
    arguments = parser.parse_args()
    roots = [path.resolve() for path in arguments.result_directory]
    if arguments.variation:
        print(variation(roots))
        return 0
    if len(roots) != 1:
        parser.error("Give one result directory to regenerate its report, or use --variation.")
    root = roots[0]
    records = collect_records(root)
    if not records:
        raise SystemExit(f"No run results found below {root}.")
    settings: dict[str, Any] = {"command": "report.py (regenerated)", "config": "-"}
    previous = root / "results.json"
    if previous.is_file():
        settings.update(json.loads(previous.read_text(encoding="utf-8")).get("settings", {}))
    report_file = write_reports(root, records, len(records), settings)
    print(f"Report: {report_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
