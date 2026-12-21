# Spike: HpsLite as a local HPS for desktop

Investigation for ansys/saf#685. Follow-up work: ansys/saf#716 (HpsLite support, with #717 GLOW and #718 desktop
orchestrator) and ansys/saf#719 (job submission for instance-like use, with #720, #721 and #722).

This branch is a spike to share findings. It is not meant to be merged as is: it vendors an unreleased
`ansys-hps-client` wheel, and the orchestrator does not launch HpsLite yet.

## What the branch changes

- **GLOW settings and auth.** New `GLOW_HPS_API_KEY` setting and `API_KEY` authentication type for desktop
  deployments. Precedence: username and password, then API key, then interactive Keycloak. `GLOW_HPS_HOST` may now
  carry an `http://` or `https://` scheme (HTTPS stays the default), so GLOW can reach HpsLite over local HTTP.
- **Docs.** HPS authentication and environment variable pages describe the API key and the scheme.
- **Tests.**
  - Unit tests for the settings, the API-key authentication precedence, and the `--hps-lite` test options.
  - The HPS integration fixtures use `GLOW_HPS_*` when `GLOW_HPS_API_KEY` is set, instead of the Docker HPS defaults.
  - `--hps-lite PATH` (pytest option, in `saf-testing`): for the test session, starts an HpsLite from that
    `hps-lite` executable with its own temporary data directory, and waits for its local evaluator. It gives the
    evaluator the same applications and environment as the Docker HPS scaler (this Python as "Python", the "Ansys SAF
    Product Environment", installed products, `SAF_PRODUCT_ENVIRONMENT` and `PYTHONPATH`). It sets
    `GLOW_HPS_HOST`, `GLOW_HPS_PORT` and `GLOW_HPS_API_KEY`, and stops the HpsLite at the end. It replaces
    `--ext-hps` and `--ext-hps-scaler`. Requires `-n 0`.

## Prerequisites

### 1. A development build of `ansys-hps-client`

HpsLite support (`ansys.hps.client.HpsLite`) and API-key authentication are only on pyhps `main` (0.14.dev0). This
branch vendors that build as `vendor/ansys_hps_client-0.14.dev0-py3-none-any.whl`. It is pinned in the root `tests`
dependency group, and a `[tool.uv]` source points `ansys-hps-client` at the wheel for the whole workspace. The wheel
pulls `ansys-hps-data-transfer-client` from its git `main`, which the lock pins to a commit.

So a plain sync from the repo root installs it:

```powershell
uv sync
```

If `UV_PYTHON` is set to another version than the one your root `.venv` uses, `uv sync` and `uv run` (including the
gitleaks pre-commit hook) rebuild `.venv` with that version. Set `UV_PYTHON` to match, for example `3.12`.

### 2. The HpsLite binary

HpsLite is not on PyPI. This spike used `hps-lite-win-x64.tar.gz` (`hps-lite` 0.0.47, about 250 MB), from the HPS
team. Extract it anywhere; `hps-lite.exe` is at the top of the archive, next to `binaries\` and `templates\`.

```powershell
tar -xzf hps-lite-win-x64.tar.gz -C C:\tools
```

### 3. Start HpsLite by hand (optional)

The tests below start their own HpsLite with `--hps-lite`. This step is only needed to try GLOW against HpsLite
outside the tests.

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

Result on this branch: 158 passed, 19 skipped (the skipped ones need Postgres).

### HPS product instances against HpsLite

After `uv sync` at the repo root:

```powershell
.\.venv\Scripts\python.exe -m pytest packages\glow-engine\tests\integration\test_pim_hps.py -m use_hps --hps-lite C:\tools\hps-lite-win-x64\hps-lite.exe -n 0
```

Result on this branch (Windows, `hps-lite` 0.0.47, mock products): 21 of 24 pass.

- Pass: `test_hps_instance_system_uses_api_key`, and for the grpc, http and tcp mock products: run a single
  instance, run a specific version, find a created instance, delete a missing instance, not find a deleted instance,
  and max execution time. The two wrong-input tests also pass.
- Fail: `test_product_instance_system_can_run_two_concurrent_instances` for all three products. The second instance
  never publishes its connection information (`wait_for_ready` times out). The evaluator allows 20 parallel tasks, so
  that is not the limit. The cause is the job-definition serialization described under "Concurrency limits" below:
  every instance is a job of its own job definition, in the single "GLOW Product Instances" project, so the second
  waits for the first, and a product instance only ends when it is deleted. The single-test run reproduces it.

### HPS job submission against HpsLite

```powershell
.\.venv\Scripts\python.exe -m pytest packages\glow-engine\tests\integration\hps_batch_job_execution -m use_hps --hps-lite C:\tools\hps-lite-win-x64\hps-lite.exe -n 0
```

Result on this branch: almost all fail. `--hps-lite` gives the evaluator the same applications and environment as the
Docker HPS scaler (this Python, the "Ansys SAF Product Environment", installed products, `SAF_PRODUCT_ENVIRONMENT`
and `PYTHONPATH`). Two HpsLite differences from a full HPS remain:

1. **Task analysis always reports no resources.** Before submitting, GLOW calls `analyze_task_definition` and raises
   `HpsJobValidationError: No available resources match the requirements` when nothing matches. HpsLite returns 0 for
   every count ("Number Accessible = 0"), even for a task definition with no requirements, while jobs do run on its
   evaluator. For the spike, GLOW logs this as a warning instead of raising (`study_definition.py`), so the job runs
   and finishes. Restore the error once HpsLite reports resources correctly.
2. **Selecting single job values by name is rejected.** GLOW reads results with
   `GET .../jobs?fields=values.output&sort=values.index` (`base.py`, `project_impl.py`). HpsLite answers 422
   `invalid parameter fields: values.output`. On the failing test project, every `fields=values.<name>` is rejected,
   for defined parameters (`input`, `hash`, `index`, `output`) and for a made-up name alike, while `fields=values`,
   `fields=id`, `fields=file_ids`, `fields=eval_status` and `sort=values.index` are accepted. So it is not about
   custom or undefined parameters: HpsLite does not accept the dotted `values.<name>` form in `fields` there, and a
   full HPS does. The same query was accepted on small projects created by hand (parameter definitions and pending
   jobs), so what triggers it is not identified.

For the spike, GLOW works around the second one by requesting `fields=values` and picking the parameters
client-side (`project_impl.py`, marked `shortcut:`). Go back to `values.<name>` once HpsLite supports it. More
differences found after those two workarounds:

3. **Job `values` hold only the outputs.** With `fields=values`, HpsLite returns only `result` and `text_result`; the
   input values GLOW sets at job creation (`x`, `y` and the reserved `index`) are not in `job.values`, although the
   jobs compute the right results. So `sort=values.index` has nothing to sort on and jobs come back in arbitrary
   order. This is why `test_hps_design_point_selection.py` fails: all design points are evaluated with correct
   values, but not in design-point order (3 retries, then "Unable to get project into expected state"). It also
   affects reading inputs back with `fetch_values_of_parameter`. Not found yet: where HpsLite keeps the inputs, or
   whether sorting by job id or creation time works.
4. **A version-less Python requirement crashes the evaluator.** The "latest Python" case (`Python` with no version)
   raises `KeyError: 'version'` in the evaluator (`task_submit_state._query_pending_tasks`), and the task stays
   `pending` forever, so `test_hps_execution_specification.py` hangs.

### Concurrency limits

Measured with a throwaway HpsLite, its single local evaluator (`max_num_parallel_tasks` 20, 20 cores) and 25 s
sleep tasks:

- **Jobs of one job definition run in parallel:** 4 jobs of one job definition all ran at the same time.
- **Different job definitions run one after another:** with 2 projects of 2 jobs each, the second project stayed
  `pending` until the first was `evaluated`. The same happens with 2 job definitions in the same project (one job
  each): the second job started only after the first finished. So the evaluator takes one job definition at a time,
  which matches its log line "No new pending tasks to submit for the current job definition".
- **Slow pickup:** the first task started about 35 s after submission in every run.

Full HPS and the PIM light server do not have this limit. It matters for solutions that run several products at
once (GLOW creates one job definition per instance), keep several projects open, or run parametric studies next to
other work. Open question: whether HpsLite has a setting for the polling or for more evaluators.

Other failures in that run: `TestHpsCustomServerUrl` connects to the Docker HPS address (`localhost:8443`), which
does not exist with HpsLite.

### Not tried yet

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
