"""REQ-020 and REQ-022 with real Terraform and AWS Emulator: prod, from creation to destruction."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

import aetherdeploy.agent.nodes.execution as execution_mod
from aetherdeploy.models import ApplicationTopology
from aetherdeploy.providers.aws.provider import AWSProvider
from aetherdeploy.terraform.generator import TerraformGenerator
from aetherdeploy.terraform.runner import TerraformRunner

from .test_req_016_templates import emulator  # noqa: F401 — fixture

HINTS = ["has-database", "has-cache", "has-queue", "has-payment"]


def prod(profile: str, folder: Path) -> Path:
    """The Terraform of prod. Only the wait changes: the emulator runs no containers."""
    topology = ApplicationTopology(project_name="shop", profile=profile, service_count=1, services=[],
                                   all_hints=HINTS, has_compose=False, compose_service_count=0)
    proposal = AWSProvider().recommend_architecture(topology.as_project_analysis(), ["prod"], topology=topology)
    main_tf = TerraformGenerator().generate(proposal, "shop", "prod")["main.tf"]
    tf_dir = folder / ".aetherdeploy" / "terraform" / "prod"
    tf_dir.mkdir(parents=True)
    (tf_dir / "main.tf").write_text(main_tf.replace("= true\n\n  # A version that never", "= false\n\n  # A version that never"), encoding="utf-8")
    (tf_dir / "terraform.tfvars.json").write_text(json.dumps({"container_image": "shop@sha256:" + "a" * 64}))
    return tf_dir


def ok(result):
    assert result.ok, (result.stderr or result.stdout)[-3000:]
    return result


@pytest.mark.parametrize("profile", ["small", "standard", "enterprise"])
def test_scn_022b_022d_prod(profile, emulator, tmp_path, monkeypatch):  # noqa: F811
    """REQ-022 SCN-022b SCN-022d"""
    tf_dir = prod(profile, tmp_path)
    terraform = TerraformRunner(env=emulator.terraform_environment("us-east-1"))
    ok(terraform.init(tf_dir))
    ok(terraform.apply(tf_dir, auto_approve=True))
    assert "No changes." in ok(terraform.plan(tf_dir)).stdout

    # The password: read it from Secrets Manager and look for it in the state.
    state = (tf_dir / "terraform.tfstate").read_text(encoding="utf-8")
    ids = {r["name"]: r["instances"][0]["attributes"]["id"] for r in json.loads(state)["resources"]
           if r["type"] == "aws_secretsmanager_secret"}
    client = secrets_manager(emulator)
    password = client.get_secret_value(SecretId=ids["db_password"])["SecretString"]
    url = client.get_secret_value(SecretId=ids["db_url"])["SecretString"]
    assert len(password) == 32 and f"app:{password}@" in url
    assert password not in state

    # It is protected, and only a person who confirms destroys it.
    direct = terraform.destroy(tf_dir, auto_approve=True)
    assert not direct.ok, "the protection stops a direct destroy"
    monkeypatch.setattr(execution_mod, "_terraform", terraform)

    def destroy(typed):
        return asyncio.run(execution_mod.execution_node({
            "project_path": str(tmp_path), "target_environments": ["prod"], "requested_action": "destroy",
            "destroy_confirmations": typed}))["deployment_result"]
    assert not destroy({}).success and terraform.resources(tf_dir)
    done = destroy({"prod": "prod"})
    assert done.success, done.environments
    assert terraform.resources(tf_dir) == []


def secrets_manager(emulator):  # noqa: F811
    return aws(emulator, "secretsmanager")


def aws(emulator, service: str):  # noqa: F811
    """A client that can only talk to the emulator."""
    import configparser

    import boto3
    keys = configparser.ConfigParser()
    keys.read(emulator.credentials)
    section = keys[keys.sections()[0]]
    return boto3.client(service, region_name="us-east-1", endpoint_url=emulator.url, verify=str(emulator.certificate),
                        aws_access_key_id=section["aws_access_key_id"],
                        aws_secret_access_key=section["aws_secret_access_key"],
                        aws_session_token=section.get("aws_session_token"))


def test_scn_020d_a_site_reaches_its_bucket(emulator, tmp_path, monkeypatch):  # noqa: F811
    """REQ-020 SCN-020d"""
    from aetherdeploy.providers.aws import site

    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("<h1>built</h1>")
    (tmp_path / "package.json").write_text('{"scripts": {"build": "vite build"}}')
    tf_dir = tmp_path / "tf"
    tf_dir.mkdir()
    topology = ApplicationTopology(project_name="shop", profile="nano", service_count=1, services=[],
                                   all_hints=[], has_compose=False, compose_service_count=0)
    proposal = AWSProvider().recommend_architecture(topology.as_project_analysis(), ["prod"], topology=topology)
    (tf_dir / "main.tf").write_text(TerraformGenerator().generate(proposal, "shop", "prod")["main.tf"], encoding="utf-8")
    terraform = TerraformRunner(env=emulator.terraform_environment("us-east-1"))
    ok(terraform.init(tf_dir))
    ok(terraform.apply(tf_dir, auto_approve=True))
    outputs = {k: v["value"] for k, v in json.loads(terraform.output(tf_dir).stdout).items()}

    monkeypatch.setattr(site, "_client", lambda name, region: aws(emulator, name))
    assert site.publish(tmp_path, outputs["s3_bucket"], outputs["distribution_id"], "us-east-1") == 1
    stored = aws(emulator, "s3").get_object(Bucket=outputs["s3_bucket"], Key="index.html")
    assert stored["Body"].read() == b"<h1>built</h1>" and stored["ContentType"] == "text/html"
    ok(terraform.destroy(tf_dir, auto_approve=True))
