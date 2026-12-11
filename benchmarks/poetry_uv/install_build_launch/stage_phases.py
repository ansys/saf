"""Split a timed stage into phases, using the output of the timed command.

Every phase starts at a line printed by SAF (or the installer) and ends where
the next phase starts; the last phase ends with the command. Phases therefore
add up to the stage time, and a slow run shows which step was slow.

A phase whose marker never appears (for example Poetry's own environment in a
UV install) is missing from the result. Only the standard library is used, so
the WSL worker can import this module.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

Lines = list[tuple[float, str]]

# (result key, marker that starts the phase). The first phase starts at 0.
INSTALL_PHASES: tuple[tuple[str, str | None], ...] = (
    ("install_startup_seconds", None),
    ("install_venv_seconds", r"^Setup virtual environment -+$"),
    ("install_tool_seconds", r"^Setup dependency management system -+$"),
    ("install_packages_seconds", r"^Install dependencies -+$"),
    ("install_dotnet_seconds", r"^Install dotnet dependencies$"),
    ("install_preload_seconds", r"^Preload solution package$"),
)
BUILD_PHASES: tuple[tuple[str, str | None], ...] = (
    ("build_prepare_seconds", None),
    ("build_python_seconds", r"Setting up python version"),
    ("build_environment_seconds", r"Creating virtual environment in"),
    ("build_wheel_seconds", r"building solution wheel"),
    ("build_dependencies_seconds", r"Wheel built successfully"),
    ("build_installer_seconds", r"Building executable installer from"),
)
STAGE_PHASES = {"install": INSTALL_PHASES, "build": BUILD_PHASES}

# Lines written by the timed command in stage.log: "[   12.345s] text".
LOG_LINE = re.compile(r"^\[\s*(?P<offset>[0-9.]+)s\] (?P<text>.*)$")


def split_phases(stage: str, lines: Lines, total: float) -> dict[str, float]:
    """Return the duration of each phase of an install or build stage."""
    phases = STAGE_PHASES.get(stage)
    if phases is None:
        return {}
    starts: list[tuple[str, float]] = []
    for key, marker in phases:
        if marker is None:
            starts.append((key, 0.0))
            continue
        pattern = re.compile(marker)
        offset = next((offset for offset, text in lines if pattern.search(text.strip())), None)
        if offset is not None:
            starts.append((key, min(offset, total)))
    starts.sort(key=lambda item: item[1])
    ends = [start for _, start in starts[1:]] + [total]
    return {key: max(0.0, end - start) for (key, start), end in zip(starts, ends, strict=True)}


def read_stage_log(path: Path) -> Lines:
    """Return the time-stamped output lines of the timed command in ``stage.log``."""
    lines: Lines = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = LOG_LINE.match(raw)
        if match:
            lines.append((float(match.group("offset")), match.group("text")))
    return lines
