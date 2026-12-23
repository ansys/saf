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

"""Proves the HpsLite authenticator against a real HpsLite. Skipped unless the ``hps-lite`` executable is found
(``HPS_LITE_PATH``, the current directory, ``./binaries`` or the PATH)."""

from collections.abc import Callable, Iterator
import json
from pathlib import Path
import subprocess

import pytest

from ansys.saf.glow._config.settings import Settings
from ansys.saf.glow._hps_auth.hps_authenticator import HpsLiteAuthenticator, create_hps_authenticator

pytestmark = pytest.mark.filterwarnings("ignore:Unverified HTTPS request.*")


@pytest.fixture(scope="module")
def hps_lite_executable() -> str:
    from ansys.hps.client.hps_lite import HpsLite, HpsLiteError  # pyright: ignore[reportMissingTypeStubs]

    try:
        return str(HpsLite().find())
    except HpsLiteError:
        pytest.skip("hps-lite executable not found")


@pytest.fixture
def start_hps_lite(hps_lite_executable: str, tmp_path: Path) -> Iterator[Callable[..., tuple[str, str]]]:
    """Start an HpsLite with its own data directory. Returns its (url, api key)."""

    def start(*extra_args: str) -> tuple[str, str]:
        result = subprocess.run(  # nosec
            [hps_lite_executable, "--data-dir", str(tmp_path), "--no-tray", "--verbosity", "0", *extra_args]
            + ["run", "--json"],
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
        )
        status = json.loads(result.stdout.strip().splitlines()[-1])
        return f"{status['url']}/hps", status.get("api_key", "")

    yield start
    subprocess.run([hps_lite_executable, "--data-dir", str(tmp_path), "stop"], capture_output=True, check=False)  # nosec


def _authenticator(monkeypatch: pytest.MonkeyPatch, url: str, api_key: str | None) -> HpsLiteAuthenticator:
    monkeypatch.setenv("GLOW_HPS_TYPE", "HPSLite")
    monkeypatch.setenv("GLOW_HPS_URL", url.removesuffix("/hps"))
    if api_key is not None:
        monkeypatch.setenv("GLOW_HPS_API_KEY", api_key)
    authenticator = create_hps_authenticator(
        Settings(glow_solution_definition="tests.mocks.solutions.minimal_solution")
    )
    assert isinstance(authenticator, HpsLiteAuthenticator)
    return authenticator


def _count_projects(authenticator: HpsLiteAuthenticator, url: str) -> int:
    from ansys.hps.client.jms import JmsApi  # pyright: ignore[reportMissingTypeStubs]

    with authenticator.get_hps_client(url) as client:  # pyright: ignore[reportUnknownVariableType]
        return len(JmsApi(client).get_projects())  # pyright: ignore[reportUnknownArgumentType]


def test_api_key_authenticates(start_hps_lite: Callable[..., tuple[str, str]], monkeypatch: pytest.MonkeyPatch):
    url, api_key = start_hps_lite()
    assert _count_projects(_authenticator(monkeypatch, url, api_key), url) == 0


@pytest.mark.parametrize("api_key", [None, "wrong-key"])
def test_missing_or_wrong_api_key_is_rejected(
    start_hps_lite: Callable[..., tuple[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    api_key: str | None,
):
    from ansys.hps.client.exceptions import ClientError  # pyright: ignore[reportMissingTypeStubs]

    url, _ = start_hps_lite()
    with pytest.raises(ClientError, match="401"):
        _count_projects(_authenticator(monkeypatch, url, api_key), url)


def test_no_api_key_is_enough_when_hps_lite_runs_without_authentication(
    start_hps_lite: Callable[..., tuple[str, str]],
    monkeypatch: pytest.MonkeyPatch,
):
    url, _ = start_hps_lite("--no-auth")
    assert _count_projects(_authenticator(monkeypatch, url, None), url) == 0
