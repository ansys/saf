# SAF install, build, and launch benchmark

This directory automates a Poetry-versus-UV comparison. It benchmarks three SAF steps only: `saf install`,
`saf build`, and the launch of the generated installer. Other parts of the
solution lifecycle are not measured.

Each step runs on prepared, minimal but real SAF solutions (one per backend),
in three sizes: `small`, `medium`, and `large`. The size concerns the number
and kinds of dependencies. The harness stores logs for every run and writes a Markdown
report with the measured numbers.

## What is measured

`install` and `build` are what the solution developer runs; `launch` is what the
user of the installer runs.

| Stage | Timed command | Un-timed preparation |
|---|---|---|
| `install` | `saf install` | Solution built from the fixture |
| `build` | `saf build` (online) or `saf build --offline-package` (offline) | Copy + `saf install` |
| `launch` | `<solution>-installer --no-ui --installation-directory <dir>` | Copy + install + build, or reuse of the installer built in the `build` stage |

Each case varies:

| Option | Values | Default |
|---|---|---|
| `--stage` | `install`, `build`, `launch` | all |
| `--os` | `Windows`, `Linux` (Linux runs through WSL on Windows) | current OS |
| `--size` | `small`, `medium`, `large` (see [Sizes](#sizes)) | all |
| `--backend` | `poetry`, `uv` | both |
| `--network` | `online`, `offline` (build and launch only) | both |
| `--run N` | number of runs per case | 3 |

## Fixture

Every run uses one shared fixture, so Poetry and UV benchmark the same
solution and only the backend differs:

```text
fixture/
  solution/            README.md and src/ (shared by both backends)
  dependencies.toml    the only list of dependencies; [sizes] lists what larger sizes add
  local_package/       source of the local wheel of the large size (built for each run)
  poetry.lock          committed base locks; both pin exactly the same versions
  uv.lock
```

Before each run, `fixture_builder.py` copies `solution/`, writes the Poetry or
UV `pyproject.toml` from `dependencies.toml` plus the size's additions, and adds
the matching lock file. The result is a normal SAF solution, so `saf install`,
`saf build`, and the installer run exactly as on a real project. Use
`python fixture_builder.py --write uv <dir>` to look at a generated solution.

The solution is a stripped-down SAF template solution. It keeps only what
`saf install`, `saf build`, and the installer launch need: a one-line
`README.md` (required by Poetry builds) and the Python modules (definition,
steps, `main.py`, UI app and layout page). Documentation, tests, CI files,
deployment files, UI assets, and images are left out, and so are the `tests`
and `style` dependency groups.

`dependencies.toml` keeps four things in mind:

- `ansys-saf-desktop-installer==1.20.0` is pinned directly in the `build`
  group instead of using `ansys-saf-sdk[build]`, which still pins 1.19.0.
- `networkx==3.6` is pinned because Poetry and UV otherwise pick different
  versions on Python 3.12 and later.
- The `doc` group is declared but empty. `saf-desktop-installer` runs
  `poetry export --with desktop,ui,doc` for Poetry offline packages and fails
  when the group does not exist.
- `poetry-version` and `uv-version` are the versions that made `poetry.lock`
  and `uv.lock`, and the lowest versions the benchmark accepts.

### Sizes

| Size | Dependencies |
|---|---|
| `small` | The fixture as is: `ansys-saf-sdk` with the `desktop`, `ui`, and `build` groups (162 packages). |
| `medium` | `small` + pinned binary wheels in the `ui` group: `duckdb`, `orjson`, `lz4`, `xxhash` (166 packages). |
| `large` | `medium` + a Git dependency (`sampleproject`), a local wheel (`saf-benchmark-local`), and a full `doc` group (Sphinx and its extensions). A private package can be added locally (see [Private index](#private-index)). |

Only the base locks are committed. When a session selects a larger size, the
harness first makes that size's locks, once and not timed, in
`results/<session>/locks/<size>/`. They start from the committed base locks, so
every base version is kept and only the added packages are resolved; the
session stops if Poetry and UV disagree or a base version would change. A size
can list exceptions in `may-change`: `large` changes `docutils` (0.23 to
0.21.2), because the Sphinx versions that support Python 3.11 need
`docutils < 0.22`. `--rerun-failed` reuses the same locks.

Packages that do not come from PyPI are listed in `[sources]` of
`dependencies.toml`: a private index, a Git repository, or a local
package, whose wheel `fixture_builder.py` builds into the solution's
`build_assets/` for each run (always the same bytes, so the hash in the locks
stays valid).

#### Private index

For security reasons, the repository contains no private index or package. The
published results were measured with a `large` solution that also included a
package from a private index. To add one, keep the change local (never commit
internal index names, URLs, or package names) and edit `fixture/dependencies.toml`:

1. Uncomment `[indexes]` and give the index a name and its URL:
   `my-index = { url = "<url>" }`.
2. Add the package to `[sources]`: `my-package = { index = "my-index" }`.
3. Add it to a group of `[sizes.large]`, with a version: `"my-package==1.2.3"` in `main`.

The credentials are never written in a file. SAF reads them from
`POETRY_HTTP_BASIC_<NAME>_USERNAME` and `POETRY_HTTP_BASIC_<NAME>_PASSWORD`
(`<NAME>`: the index name in upper case, `-` replaced by `_`); when they are not
set, `run_benchmarks.py` asks for them at the start, before any run (the
password is not shown). They only live in that process and the runs it starts
(WSL included), and UV gets them as `UV_INDEX_<NAME>_*`. The URL, its host name,
and the password are replaced by `***` in the logs and results.

If the private package needs other versions of packages that `small` already
uses, the session stops at the lock step and lists them: add them to
`may-change` in `[sizes.large]`.

To add a size, add a `[sizes.<name>]` table to `dependencies.toml`. A short
session such as `python run_benchmarks.py --size <name> --stage install --run 1`
checks it: it stops before any timed run if the size cannot be locked.

### Updating the base locks

After editing `dependencies.toml`, update both locks (run from PowerShell or
`cmd`, with `uv` on `PATH`; Poetry runs through `uv tool run`):

```powershell
python fixture_builder.py --relock            # keep current versions where possible
python fixture_builder.py --relock --upgrade  # move to the latest allowed versions
python fixture_builder.py --check             # verify both locks pin the same versions
```

`--relock` only writes the locks when Poetry and UV resolved exactly the same
versions; otherwise it lists the packages to pin in `dependencies.toml`.

## Setup

1. Install the SAF CLI and make `saf` available on `PATH`, or set
   `saf_executable` in a configuration file. The fixture requires SAF CLI
   4.5 or later: older versions cannot install UV solutions. The report shows
   the SAF CLI version and path used on each OS.
2. For Linux cases from Windows, set up a WSL distribution with Python 3.11+
   and the SAF CLI, then copy `config.example.json` to `config.local.json` and
   adjust the `wsl` section.

`config.local.json` is found automatically beside the script (use `-c` for
another file).

| Key | Description |
|---|---|
| `saf_executable` | SAF CLI for native runs. Default: `saf` on `PATH`. |
| `fixture_directory` | Shared fixture folder. Default: `fixture`. |
| `work_root` | Scratch workspaces and cached installers for native runs. Default: `.work`. |
| `timeout_seconds` | Per-command timeout; `0` or `null` disables it. Default: 3600. |
| `isolate_caches` | Each run gets its own empty Poetry/UV/pip caches inside its workspace. `false` uses the user's caches (not reproducible). Default: `true`. |
| `poetry_version` | Poetry version to benchmark, such as `"2.5.1"`; at least `poetry-version` of `fixture/dependencies.toml`. Default: that version. |
| `uv_version` | UV version to benchmark, such as `"0.13.7"`; at least `uv-version` of `fixture/dependencies.toml`. Default: the `uv` on `PATH`. |
| `forward_environment` | Extra variable names forwarded to WSL. |
| `wsl.distribution` | WSL distribution. Default: the WSL default distribution. |
| `wsl.python`, `wsl.saf_executable` | Python and SAF CLI inside WSL. |
| `wsl.work_root` | Linux-side scratch directory (kept off `/mnt` for realistic I/O). |

### Choosing the Poetry and UV versions

Set `poetry_version` and `uv_version` in `config.local.json` to benchmark
specific versions, for example to compare two UV releases in two sessions:

```json
{ "poetry_version": "2.5.1", "uv_version": "0.13.7" }
```

Versions older than the ones that made the committed locks are refused (see
below).

- **Poetry**: SAF installs the Poetry version written in the solution's
  `pyproject.toml` (`build-system-version`) for `saf install`, `saf build`, and
  the launch. The harness writes `poetry_version` there instead of the value of
  `dependencies.toml`.
- **UV**: the SAF CLI and the installer use the first `uv` on `PATH`. The
  harness downloads the requested `uv` wheel from PyPI once per session
  (checksum verified, not timed), keeps only its executables in
  `<work_root>/<session>/tools/`, and puts them first on `PATH` for every run
  (also inside WSL, with the Linux build).
- Both versions are checked on PyPI before the session starts, and the report
  shows them in its header and in the Environment table.
- **No older versions.** The committed locks were made with Poetry 2.5.1 and
  uv 0.13.7 (`poetry-version` and `uv-version` in `fixture/dependencies.toml`).
  The session stops before any run when `poetry_version` or `uv_version` is
  lower, and, without `uv_version`, when the `uv` on `PATH` is lower. Older
  versions would not keep the lock as it is: uv 0.9.2, for example, relocks
  `uv.lock` inside the timed `saf install` (different pre-release setting),
  adding resolution time to the measurement. Newer versions are accepted.
- `fixture_builder.py --relock` and the larger-size locks still use the Poetry
  version of `dependencies.toml` and the `uv` on `PATH`. When you relock with a
  newer tool, also raise `poetry-version` or `uv-version` in
  `dependencies.toml`, so the minimum follows the lock.

## Commands

> **Run the benchmark alone on the machine.** Every run downloads packages,
> writes thousands of files, and uses the CPU, so anything else running at the
> same time changes the times: another benchmark session, large downloads or
> uploads (OneDrive, Teams, a browser), Windows Update, or a heavy build. The
> harness does not detect this. Close what you can, keep the machine plugged in,
> and do not start a second session until the first one has finished.

Run from this directory or with the full path:

```powershell
python benchmarks\poetry_uv\install_build_launch\run_benchmarks.py
```

Without options the default matrix runs on the current OS: 3 runs each of
`install`, `build` (online and offline), and `launch` (online and
offline), for all sizes and both backends: 30 runs per size. A cold build can
take several minutes, so check the selection with `--dry-run` first.

```powershell
# Preview the default matrix
python run_benchmarks.py --dry-run

# install only, 5 runs
python run_benchmarks.py --stage install --size small --run 5

# large only
python run_benchmarks.py --size large

# launch for UV offline on Linux (WSL)
python run_benchmarks.py --stage launch --os Linux --backend uv --network offline

# Both operating systems from Windows
python run_benchmarks.py --os Windows Linux --size small
```

| Option | Description |
|---|---|
| `--config PATH` | Use a JSON configuration file. |
| `--output-dir PATH` | Result directory inside this folder. Default: `results/<timestamp>`. |
| `--dry-run` | Print the selected runs without running them. |
| `--fail-fast` | Stop after the first failed run. |
| `--keep-workspace` | Keep each run's `.venv`, `dist`, and installed files. |
| `--warm-cache` | Install only: each run first fills its own package caches with an un-timed `saf install`, then times a fresh `saf install` that finds every package in them. See [Cold and warm cache](#cold-and-warm-cache). |
| `--retries N` | Re-run a run up to N times on a fresh workspace after a transient failure (network drop, SAF's PyPI check failing, Windows temp-file lock). Default: 2. |
| `--retry-delay SECONDS` | Wait before each retry, multiplied by the attempt number. Default: 60. |
| `--rerun-failed` | With `--output-dir` of an existing session: re-run only the runs of that session that did not pass (failed or never started), keep their old logs in `previousN/`, and rebuild the report. The session's own selection (`--os`, `--size`, `--run`, `--warm-cache`, ...) is reused unless you give selection options yourself. |

Failed attempts are kept in `attemptN/` inside the run folder, and the report
shows the number of attempts for every run. Other failures (for example a
wrong password or a real build error) are never retried.

```powershell
# After a long session, re-run only what failed; the session's options are reused
python run_benchmarks.py --output-dir results\20261201T090117Z --rerun-failed
# Reusing the session's selection: --os Windows Linux --run 1
```

Runs of a case alternate between Poetry and UV (`run1` Poetry, `run1` UV,
`run2` Poetry, and so on) so that drift in machine or network speed affects
both backends equally.

### Cold and warm cache

By default every run is **cold**: it gets its own empty Poetry, UV, and pip
caches and downloads every package, like a first install on a new machine or
in CI. Build and launch are always cold (the installer always runs on a clean
machine).

`--warm-cache` measures `saf install` when the packages are already cached,
like a developer installing again on their own machine. Each run first runs
`saf install` once (not timed) to fill its own caches, then removes only the
environments (`.venv` and `.poetry/.venv`) and times a fresh `saf install`.
SAF then repeats its whole setup (including installing Poetry), but every
package comes from the cache. The caches stay inside the run's workspace, so
warm runs are as reproducible as cold ones. Run cold and warm as two sessions:

```powershell
python run_benchmarks.py --stage install --run 5
python run_benchmarks.py --warm-cache --run 5
```

## Results

Each session writes to `results/<timestamp>/`:

```text
results/<timestamp>/
  report.md                              Markdown report
  results.json                           all records and settings
  install/<OS>/<size>/<Backend>/runN/
  build/<OS>/<size>/<network>/<Backend>/runN/
  launch/<OS>/<size>/<network>/<Backend>/runN/
      stage.log        timed command output, each line time-stamped
      preparation.log  un-timed preparation commands
      worker.log       worker console output
      result.json      timings, sizes, tool versions, status
```

The report contains only what compares the backends:

- the session (command, host, cold or warm cache, passed and failed runs);
- a Poetry versus UV table per stage: the median time per backend with the
  fastest and slowest run, which one is faster by how much, and the passed
  runs of each backend (install has no Network column: it has no online or
  offline variant);
- the median time of each phase per stage (see below);
- tool versions per OS;
- failures with log paths.

Everything else measured for each run (phase times of every run, preparation
time, installer and environment sizes, attempts) is kept in `results.json` and
in each run's `result.json`.

The report uses the **median**, not the mean. A run can be much slower than the
others (busy machine, stalled download, retry) but never much faster, so one
slow run pulls the mean up. Example: Poetry runs of 119.0, 119.7, 120.9, 123.4,
and 167.9 s have a mean of 130.2 s, a time no run actually took, but a median
of 120.9 s. With the mean, such a run would also move the Poetry versus UV
percentage by several points, depending only on which backend it hit. The
fastest and slowest runs are shown next to the median, so a disturbed run
stays visible.

### Phases

Every stage is split into phases that add up to the stage time of each run, so
a slow run shows which step was slow (the report shows the median of each phase,
so its columns add up to about the total, not exactly). Install and build phases
start at lines printed by
`saf install` and `saf build` (each `stage.log` line is time-stamped, see
`stage_phases.py`); launch phases use the durations printed by the installer.

| Stage | Phases |
|---|---|
| install | Startup, Create venv (Poetry only), Install Poetry (Poetry only), Install packages, Dotnet, Preload |
| build | Prepare, Python, Build environment, Solution wheel, Dependencies, Package installer |
| launch | Startup, Deploy + dependencies, Preload |

`report.py` fills in install and build phases from `stage.log` for results
recorded before phases were stored, so older sessions can be regenerated too.

### How much the results vary

The report does not discuss the network. For presentations, measure once how
much the times vary with the conditions (internet connection, machine load),
from a few clean sessions, cold and warm:

```powershell
python report.py --variation results\<session1> results\<session2> results\<session3>
```

It prints three short tables, in seconds:

1. **How much runs vary within a session**: the typical time of each case and
   how much its runs differ from it, in s and %. The variation is calculated
   with the standard deviation formula,
   $s = \sqrt{\frac{1}{n-1}\sum_{i=1}^{n}(t_i - \bar{t})^2}$, where $t_i$ are
   the run times and $\bar{t}$ their mean; the percentage is $s / \bar{t}$.
2. **How much the same case changes between sessions**: the lowest and highest
   session median of each case and their difference. Medians, so one disturbed
   run does not make a whole session look different. Needs two or more sessions
   with the same cases and cache mode.
3. **What a warm package cache saves**: cold and warm time of each `saf install`
   case and the difference. Needs a cold and a `--warm-cache` session.

It ends with a summary you can quote, for example:

```text
- Run to run, times vary by about +/-2%.
- On another day, the same case is typically 4% different (at most 8%), with the internet connection and the machine load.
- With a warm package cache, `saf install` is 14% faster with Poetry.
- With a warm package cache, `saf install` is 33% faster with UV.
```

Only use sessions that ran alone on the machine, ideally on different days or
times. A session that overlapped with another benchmark or a large download
makes the numbers larger.

To check why a single run was slow, compare its phase times (in its
`result.json`) with the other runs of the same case: if a step that downloads
nothing, such as Preload, is slow too, the machine was busy.

To merge results, such as Windows and Linux sessions run separately, copy the
run trees into one directory and regenerate the report:

```powershell
python report.py results\<timestamp>
```

## Notes

- Run one session at a time, with nothing heavy running beside it (see the
  warning under [Commands](#commands)); the harness does not detect it.
- On Windows, start the harness from PowerShell or `cmd`. A Git Bash/MSYS
  shell exports a Unix-style `PATH`, so `saf install` cannot find `uv` or
  start Poetry's helper process.
- Scratch workspaces are deleted after each run unless `--keep-workspace` is
  used; logs and results are always kept.
- `launch` creates the solution shortcut as the real installer does. The
  harness removes the shortcut reported by the installer after each run.
- On Windows, the installer requires WebView2 and Windows long paths enabled.
  Otherwise the `--no-ui` run fails and the reason is in `stage.log`.

## Implementation

```text
run_benchmarks.py    command line, matrix, WSL dispatch, result tree
lifecycle_stage.py   one timed stage in a sandboxed workspace (stdlib only)
report.py            Markdown report; can regenerate from a result tree; --variation across sessions
stage_phases.py      splits install and build into phases from stage.log (stdlib only)
fixture_builder.py   builds each run's solution from fixture/; --relock, --check, --write
fixture/             shared solution, dependencies.toml (with [sizes]), base poetry.lock and uv.lock
```

## Published results (December 2026)

Two sessions, 360 runs, all passed: cold cache for all stages (5 runs per case),
and warm cache for `saf install`. SAF CLI 4.5.dev0, installer 1.20.0, Poetry
2.5.1, uv 0.13.7, Python 3.12, on one Windows 11 machine and WSL2 (Ubuntu 22.04)
on the same machine. At the time, `large` also included a package from a
private index. Absolute times depend on the machine and network; compare the
Poetry/UV difference, not the seconds.

Median time saved by UV, and how many times faster it is, over the three sizes:

| Command | Windows: saved | Windows: UV faster | Linux (WSL2): saved | Linux (WSL2): UV faster |
|---|---:|---:|---:|---:|
| `saf install` | 67–68 s | 2.0–2.4× | 58–83 s | 4.2–5.1× |
| `saf install`, packages already cached | 70–73 s | 2.9–3.0× | 50–60 s | 4.9–5.0× |
| `saf build` (online and offline) | 45–57 s | 1.2–1.3× | 9–28 s | 1.02–1.05× |
| Installer launch (online and offline) | 57–76 s | 1.7–2.0× | 35–66 s | 2.7–3.5× |

- **UV is faster for every command, size, and OS**, but not the "10×" uv is
  known for. Runs of the same case vary by about ±2%, far less than these
  differences, except for the Linux builds.
- **Most of the gain is that SAF no longer installs Poetry.** With Poetry, SAF
  creates a venv and installs Poetry before installing anything (about 67 s on
  Windows, 29 s on Linux), and the Poetry installer does it again on the user's
  machine.
- **Installing packages from scratch takes the same time on Windows** with both
  tools (about 19–32 s). uv is much faster on Linux (6–9×) and when packages are
  already cached, because it links files from its cache instead of copying them.
- **Builds gain the least:** getting Python (compiled from source on Linux,
  about 300 s) and PyInstaller take the same time with both. The backend steps
  alone are about 2× faster with UV online.
- **Dependency resolution** (measured separately, not by this benchmark):
  `uv lock` is about 4× faster than `poetry lock` with empty caches and 9× with
  filled caches. Users see it when they add or update a dependency, not when
  they install, build, or launch.
