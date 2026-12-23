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

import logging
from enum import Enum
from pathlib import Path
import subprocess

import httpx2
from tenacity import RetryError, TryAgain, retry, stop_after_attempt, wait_fixed

from ansys.saf.testing._hps.scripts.hps_installer import (
    HPS_DEPLOYMENTS_DIRECTORY,
    configuring_hps_deployment,
    get_hps_external_name,
)
from ansys.saf.testing._pytest.platform_specific import is_ci_run

logger = logging.getLogger(__name__)


class HpsDeploymentProcess:
    compose_file: Path = HPS_DEPLOYMENTS_DIRECTORY / "docker-compose.yaml"

    @classmethod
    def run(cls, deployment_type: Enum) -> None:
        hps_external_name = get_hps_external_name(deployment_type)
        configuring_hps_deployment(hps_external_name)
        cmd = ["docker", "compose", "-f", cls.compose_file.as_posix(), "up", "-d", "--wait-timeout", "200"]
        if is_ci_run():
            cmd.append("--pull=never")
        try:
            subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True)
            cls._wait_for_healthy()
            cls._wait_for_rms_ready(hps_external_name)
        except subprocess.CalledProcessError as err:
            logger.exception(err.output)
            cls._collect_logs(log_output=True)
            raise
        except RetryError:
            logger.exception("HPS services did not become ready after startup")
            cls._collect_logs(log_output=True)
            raise

    @classmethod
    @retry(stop=stop_after_attempt(300), wait=wait_fixed(1))
    def _wait_for_healthy(cls) -> None:
        cmd = ["docker", "compose", "-f", cls.compose_file.as_posix(), "logs", "jms"]
        result = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True)
        if "Worker is running, reporting ready" not in result:
            raise TryAgain

    @classmethod
    @retry(stop=stop_after_attempt(300), wait=wait_fixed(1))
    def _wait_for_rms_ready(cls, hps_external_name: str) -> None:
        url = f"https://{hps_external_name}:8443/hps/rms/api/v1"
        try:
            response = httpx2.get(url, timeout=5)
        except httpx2.RequestError as err:
            raise TryAgain from err
        if response.status_code != 200:
            raise TryAgain

    @classmethod
    def stop(cls) -> None:
        cmd = ["docker", "compose", "-f", cls.compose_file.as_posix(), "down", "-v"]
        cls._collect_logs()
        try:
            subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True)
        except subprocess.CalledProcessError as err:
            logger.exception(err.output)
            raise

    @classmethod
    def _collect_logs(cls, *, log_output: bool = False) -> None:
        # Append to preserve startup diagnostics across teardown and restarts.
        try:
            log_file = Path("hps_deployment_logs.txt").open("a", encoding="utf-8")
        except OSError:
            logger.exception("Could not open HPS deployment diagnostics file")
            return
        with log_file as f:
            for arguments in (["ps", "--all"], ["logs", "--no-color"]):
                cmd = ["docker", "compose", "-f", cls.compose_file.as_posix(), *arguments]
                f.write(f"\n=== {' '.join(cmd)} ===\n")
                try:
                    result = subprocess.run(
                        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30
                    )
                except (OSError, subprocess.TimeoutExpired) as err:
                    logger.exception("Could not collect HPS diagnostics: %s", cmd)
                    f.write(f"Could not collect diagnostics: {err}\n")
                    continue
                f.write(result.stdout)
                f.write(f"\nExit code: {result.returncode}\n")
                if result.returncode:
                    logger.error("HPS diagnostic command failed (%s): %s\n%s", result.returncode, cmd, result.stdout)
                elif log_output:
                    logger.error("HPS startup diagnostics (%s):\n%s", " ".join(arguments), result.stdout)

    @classmethod
    def restart(cls, deployment_type: Enum) -> None:
        cls.stop()
        cls.run(deployment_type)
