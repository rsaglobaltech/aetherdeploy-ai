"""REQ-024 — Una versión que falla no se queda."""
from __future__ import annotations

import asyncio
import json
import re
from types import SimpleNamespace

import pytest

import aetherdeploy.agent.nodes.execution as execution_mod
from aetherdeploy.providers.aws import running as running_mod
from aetherdeploy.providers.aws.running import running_version

from .conftest import WITH_SERVER, block, generate
from safety.conftest import deployed

OLD, NEW = "repo@sha256:" + "1" * 64, "repo@sha256:" + "2" * 64


@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_024a_ecs_goes_back_by_itself(profile):
    """REQ-024 SCN-024a"""
    service = block(generate(profile), 'resource "aws_ecs_service" "app"')
    assert re.search(r"deployment_circuit_breaker \{\s+enable\s+= true\s+rollback\s+= true", service)
    assert re.search(r"wait_for_steady_state\s+= true", service)


class FakeEcs:
    def __init__(self, image: str | None, running: int = 1, status: str = "ACTIVE"):
        self.image, self.running, self.status = image, running, status

    def describe_services(self, cluster, services):
        assert (cluster, services) == ("shop-prod", ["shop-prod"])
        if self.image is None:
            return {"services": []}
        return {"services": [{"status": self.status, "deployments": [
            {"status": "ACTIVE", "taskDefinition": "failed", "runningCount": 0},
            {"status": "PRIMARY", "taskDefinition": "td", "runningCount": self.running}]}]}

    def describe_task_definition(self, taskDefinition):
        assert taskDefinition == "td"
        return {"taskDefinition": {"containerDefinitions": [{"image": self.image}]}}


def test_scn_024a_which_version_is_running():
    """REQ-024 SCN-024a"""
    assert running_version("shop-prod", "us-east-1", FakeEcs(OLD)) == OLD
    assert running_version("shop-prod", "us-east-1", FakeEcs(NEW, running=0)) is None
    assert running_version("shop-prod", "us-east-1", FakeEcs(None)) is None


@pytest.fixture
def shop(tmp_path, terraform, monkeypatch):
    folder = tmp_path / "shop"
    folder.mkdir()
    tf_dir = deployed(folder, "prod") / ".aetherdeploy" / "terraform" / "prod"
    (tf_dir / "terraform.tfvars.json").write_text(json.dumps({"container_image": NEW}))
    probed = []

    async def ok(endpoints, **_):
        probed.append(endpoints)
        return SimpleNamespace(ok=True, any_probed=False, checks=[], summary=lambda: "")
    monkeypatch.setattr(execution_mod, "check_endpoints", ok)
    return folder


def deploy(folder, monkeypatch, image, running=1):
    monkeypatch.setattr(running_mod, "_client", lambda region: FakeEcs(image, running))
    return asyncio.run(execution_mod._deploy_prod(folder, None, SimpleNamespace(region="us-east-1"), "prod"))


@pytest.mark.parametrize("apply_fails", [False, True])
def test_scn_024a_the_person_knows_the_previous_version_stays(shop, terraform, monkeypatch, apply_fails):
    """REQ-024 SCN-024a — whether or not Terraform noticed."""
    terraform.fail_apply = apply_fails
    result = deploy(shop, monkeypatch, OLD)
    assert not result["success"]
    assert OLD in result["error"] and "previous version" in result["error"]
    assert result["running_image"] == OLD
    assert ("apply failed" in result["error"]) == apply_fails, "the reason Terraform gives is not lost"


@pytest.mark.parametrize("apply_fails", [False, True])
def test_scn_024b_the_first_version_fails(shop, terraform, monkeypatch, apply_fails):
    """REQ-024 SCN-024b"""
    terraform.fail_apply = apply_fails
    result = deploy(shop, monkeypatch, NEW, running=0)
    assert not result["success"]
    assert "no previous version" in result["error"]
    assert ("apply failed" in result["error"]) == apply_fails, "the reason Terraform gives is not lost"


def test_scn_024_a_version_that_works(shop, terraform, monkeypatch):
    """REQ-024 SCN-024a"""
    result = deploy(shop, monkeypatch, NEW)
    assert result["success"] and result["running_image"] == NEW


def test_scn_024_another_failure_keeps_its_own_message(shop, terraform, monkeypatch):
    """REQ-024 SCN-024a — Terraform failed, but the new version does run."""
    terraform.fail_apply = True
    result = deploy(shop, monkeypatch, NEW)
    assert "apply failed" in result["error"] and "previous version" not in result["error"]


def test_scn_024_aws_does_not_answer(shop, terraform, monkeypatch):
    """REQ-024 SCN-024a — not knowing is not a success."""
    monkeypatch.setattr(running_mod, "_client", lambda region: (_ for _ in ()).throw(RuntimeError("no network")))
    result = asyncio.run(execution_mod._deploy_prod(shop, None, SimpleNamespace(region="us-east-1"), "prod"))
    assert not result["success"] and "no network" in result["error"]
