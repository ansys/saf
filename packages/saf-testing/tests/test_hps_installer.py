"""Tests for the HPS installer."""

import json
from pathlib import Path

import yaml

from ansys.saf.testing._hps.scripts import hps_installer


def test_configuring_keycloak_enables_action_tokens_without_duplicate_service(monkeypatch, tmp_path: Path):
    deployment = tmp_path / "deployment"
    keycloak_dir = deployment / "config" / "keycloak"
    keycloak_dir.mkdir(parents=True)

    root_compose = deployment / "docker-compose.yaml"
    root_compose.write_text(
        yaml.safe_dump(
            {
                "include": ["config/keycloak/keycloak-compose.yaml"],
                "services": {"application": {"image": "example/application"}},
            },
        ),
    )
    included_compose = keycloak_dir / "keycloak-compose.yaml"
    base_service = {
        "image": "quay.io/keycloak/keycloak:26.1.3",
        "command": "start --db=postgres --features=token-exchange",
        "environment": {"KC_BOOTSTRAP_ADMIN_USERNAME": "keycloak"},
        "profiles": ["stable", "backend"],
    }
    included_compose.write_text(yaml.safe_dump({"services": {"keycloak": base_service}}))

    realm = {
        "clients": [
            {"clientId": "rep-jms-web", "redirectUris": []},
            {"clientId": "rep-impersonation", "protocolMappers": []},
        ],
        "users": [
            {
                "serviceAccountClientId": "rep-impersonation",
                "clientRoles": {"rep-impersonation": []},
            },
        ],
    }
    (keycloak_dir / "realm.json").write_text(json.dumps(realm))

    monkeypatch.setattr(hps_installer, "HPS_DEPLOYMENTS_DIRECTORY", deployment)
    monkeypatch.setattr(hps_installer, "HPS_DEPLOYMENTS_CONFIG", deployment / ".env")
    (deployment / ".env.bak").write_text("EXTERNAL_NAME=localhost\n")

    docker_builds = []
    monkeypatch.setattr(hps_installer.subprocess, "run", lambda *args, **kwargs: docker_builds.append((args, kwargs)))

    hps_installer.configuring_keycloak()
    hps_installer.configuring_keycloak()
    hps_installer.configuring_hps_deployment("hps.example")

    root_services = yaml.safe_load(root_compose.read_text())["services"]
    assert root_services == {"application": {"image": "example/application"}}

    configured_service = yaml.safe_load(included_compose.read_text())["services"]["keycloak"]
    assert configured_service["image"] == "keycloak-action-token:26.1.3"
    assert configured_service["command"] == base_service["command"]
    assert configured_service["profiles"] == base_service["profiles"]
    assert configured_service["environment"]["KC_BOOTSTRAP_ADMIN_USERNAME"] == "keycloak"
    assert (
        configured_service["environment"]["KC_SPI_REALM_RESTAPI_EXTENSION_JOB_ACTION_TOKEN_REALMS"]
        == "${KC_JOB_ACTION_TOKEN_REALMS}"
    )
    configured_environment = (deployment / ".env").read_text()
    assert configured_environment.count("KC_JOB_ACTION_TOKEN_REALMS=rep") == 1
    assert "EXTERNAL_NAME=hps.example" in configured_environment

    configured_realm = json.loads((keycloak_dir / "realm.json").read_text())
    assert configured_realm["users"][0]["clientRoles"]["rep-impersonation"].count("manage-job-access-token") == 1
    assert "http://localhost:*" in configured_realm["clients"][0]["redirectUris"]
    assert sum(mapper["name"] == "rep-jms-aud" for mapper in configured_realm["clients"][1]["protocolMappers"]) == 1

    assert docker_builds[0][0][0] == ["docker", "build", "-t", "keycloak-action-token:26.1.3", "."]
