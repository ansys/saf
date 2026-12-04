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

from enum import Enum
from typing import TypeVar

E = TypeVar("E", bound=Enum)


def deployment_from_name(name: str, deployment_enum: type[E]) -> E:
    if name == "MultiContainer" and name not in deployment_enum.__members__:
        name = "DockerCompose"
    return deployment_enum[name]


def is_containerized_deployment(deployment_type: Enum) -> bool:
    return deployment_type.name in {"DockerCompose", "MultiContainer", "SingleContainer"} or deployment_type.value in {
        "DockerCompose",
        "MultiContainer",
        "SingleContainer",
    }
