# Spike: HpsLite as a local HPS for desktop

Investigation for ansys/saf#685. Follow-up work: ansys/saf#716 (HpsLite support, with #717 GLOW and #718 desktop
orchestrator) and ansys/saf#719 (job submission for instance-like use, with #720, #721 and #722).

This branch is a spike to share findings. It is not meant to be merged as is: it needs an unreleased
`ansys-hps-client`, and the orchestrator does not launch HpsLite yet.

## What the branch changes

- **GLOW settings and auth.** New `GLOW_HPS_API_KEY` setting and `API_KEY` authentication type for desktop
  deployments. Precedence: username and password, then API key, then interactive Keycloak. `GLOW_HPS_HOST` may now
  carry an `http://` or `https://` scheme (HTTPS stays the default), so GLOW can reach HpsLite over local HTTP.
- **Docs.** HPS authentication and environment variable pages describe the API key and the scheme.
- **Tests.**
  - Unit tests for the settings, the API-key authentication precedence, and the evaluator registration helper.
  - The HPS integration fixtures use `GLOW_HPS_*` when `GLOW_HPS_API_KEY` is set, instead of the Docker HPS defaults.
  - `--hps-lite PATH` (pytest option, in `saf-testing`): starts an HpsLite from that `hps-lite` executable with its
    own temporary data directory, waits for its local evaluator, sets `GLOW_HPS_HOST`, `GLOW_HPS_PORT` and
    `GLOW_HPS_API_KEY` for the session, and stops it at the end. It replaces `--ext-hps` and `--ext-hps-scaler`.
    In `test_pim_hps.py` it also registers the test Python on the evaluator. Requires `-n 0`.
  - `--register-local-hps-python`: registers the test Python as a "Python" application on an HpsLite you started
    yourself, then removes it (with `--ext-hps --ext-hps-scaler` and the `GLOW_HPS_*` variables set). GLOW's HPS job
    script needs that application to run. It requires `-n 0`, and refuses to overwrite a registered Python of the same
    version.

## Prerequisites

### 1. A development build of `ansys-hps-client`

HpsLite support (`ansys.hps.client.HpsLite`) and API-key authentication are only on pyhps `main` (0.14.dev0). The
lock has 0.13.0. Install the dev build into the environment you run the glow-engine tests in, for example:

```powershell
uv pip install --python .\.venv\Scripts\python.exe "ansys-hps-client @ git+https://github.com/ansys/pyhps.git@9a81a3b6a3d1170cd30878614c4725b4d4591c75"
```

That commit is "Update HPS Lite integration and add hps-lite stop support" (ansys/pyhps#943). It also pulls
`ansys-hps-data-transfer-client` from its git `main`.

`uv sync` and `uv run` reinstall the locked 0.13.0. Run the tests with the venv's `python -m pytest`, or with
`uv run --no-sync`.

### 2. The HpsLite binary

HpsLite is not on PyPI. This spike used `hps-lite-win-x64.tar.gz` (`hps-lite` 0.0.47, about 250 MB), from the HPS
team. Extract it anywhere; `hps-lite.exe` is at the top of the archive, next to `binaries\` and `templates\`.

```powershell
tar -xzf hps-lite-win-x64.tar.gz -C C:\tools
```

### 3. Start HpsLite and point GLOW at it (only without `--hps-lite`)

The tests below start their own HpsLite with `--hps-lite`, so this step is only needed to try GLOW by hand or to
reuse a running instance.

`hps-lite run --json` starts HpsLite in the background if it is not running, and prints its URL and API key. It is
safe to call again: it returns the running instance. By default the data dir is
`%LOCALAPPDATA%\Ansys\HPS\Lite`; pass `--data-dir` to use another one.

```powershell
$hps = & C:\tools\hps-lite-win-x64\hps-lite.exe run --json | ConvertFrom-Json
$uri = [Uri]$hps.url
$env:GLOW_HPS_HOST = "$($uri.Scheme)://$($uri.Host)"
$env:GLOW_HPS_PORT = $uri.Port
$env:GLOW_HPS_API_KEY = $hps.api_key
```

To stop it:

```powershell
& C:\tools\hps-lite-win-x64\hps-lite.exe stop
```

## Tests

### Unit tests (no HpsLite needed)

These pass with both the released 0.13.0 and the dev client, because they mock the HPS client:

```powershell
cd packages\glow-engine
.\.venv\Scripts\python.exe -m pytest tests\unit\test_config.py tests\unit\test_hps_authorization.py tests\unit\test_local_hps_evaluator.py tests\unit\routes\test_desktop.py -n 0
```

Result on this branch: 163 passed, 19 skipped (the skipped ones need Postgres).

### HPS product instances against HpsLite

With the dev client installed:

```powershell
.\.venv\Scripts\python.exe -m pytest packages\glow-engine\tests\integration\test_pim_hps.py -m use_hps --hps-lite C:\tools\hps-lite-win-x64\hps-lite.exe -n 0
```

To use an HpsLite you started yourself instead (step 3), replace `--hps-lite PATH` with
`--ext-hps --ext-hps-scaler --register-local-hps-python`. Run only one such session at a time: the evaluator
configuration is shared. If a run is interrupted, check that the temporary "Python" application was removed from the
evaluator.

Result on this branch (Windows, `hps-lite` 0.0.47, mock products): 21 of 24 pass.

- Pass: `test_hps_instance_system_uses_api_key`, and for the grpc, http and tcp mock products: run a single
  instance, run a specific version, find a created instance, delete a missing instance, not find a deleted instance,
  and max execution time. The two wrong-input tests also pass.
- Fail: `test_product_instance_system_can_run_two_concurrent_instances` for all three products. The second instance
  never publishes its connection information (`wait_for_ready` times out). The evaluator allows 20 parallel tasks, so
  that is not the limit; the cause is not investigated yet.

### Not tried yet

- HPS batch jobs and parametric studies (`tests\integration\hps_batch_job_execution`, marker `use_batch_job`)
  against HpsLite. They would also need the evaluator Python registration, which is only wired into
  `test_pim_hps.py` today.
- Real products (MAPDL, Fluent, Mechanical). Only the mock products from the test suite were run. It is unknown
  whether HpsLite resolves product software requirements from `AWP_ROOT###`.
- Linux, and secure local transport (UDS, WNUA) with HpsLite.

## Known gaps

- `/desktop:hps-auth-info` falls into interactive Keycloak authentication when only an API key is set. The client
  API calls it on desktop (#717).
- The desktop orchestrator does not launch, configure or stop HpsLite, and does not register the solution's Python on
  the evaluator (#718).
- How to choose between a remote HPS and a local HpsLite, for both product instances and jobs, is open: a
  `GLOW_HPS_URL` setting, an `HPSLite` instance system value, or a `GLOW_HPS_TYPE` setting (#717, #718).
