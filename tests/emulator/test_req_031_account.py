"""REQ-027, REQ-029, REQ-031 and REQ-032 with real Terraform and AWS Emulator."""
from __future__ import annotations

import asyncio
import json
import os

import pytest

from aetherdeploy.github import setup
from aetherdeploy.models import ApplicationTopology
from aetherdeploy.providers.aws import mirror
from aetherdeploy.providers.aws.provider import AWSProvider
from aetherdeploy.secrets.external import supplied, variable_for
from aetherdeploy.secrets.detector import detect_secrets
from aetherdeploy.secrets.generator import generate_secrets_tf
from aetherdeploy.terraform.generator import TerraformGenerator
from aetherdeploy.terraform.runner import TerraformRunner
from aetherdeploy.terraform.state_backend import backend_file

from .test_req_016_templates import emulator  # noqa: F401 — fixture
from .test_req_022_prod import aws, ok

VALUE = "a-test-value-of-the-emulator"


@pytest.fixture
def shop(tmp_path):
    folder = tmp_path / "shop"
    folder.mkdir()
    (folder / ".env.example").write_text("PAYMENTS_API_KEY=\n", encoding="utf-8")
    return folder


def proposal():
    topology = ApplicationTopology(project_name="shop", profile="small", service_count=1, services=[],
                                   all_hints=["has-database"], has_compose=False, compose_service_count=0)
    return AWSProvider().recommend_architecture(topology.as_project_analysis(), ["prod"], topology=topology)


def runner(emulator):  # noqa: F811
    # Terraform reads the keys of the application from the environment when it runs.
    given = {"TF_VAR_app_secrets": os.environ["TF_VAR_app_secrets"]} if "TF_VAR_app_secrets" in os.environ else {}
    return TerraformRunner(env={**emulator.terraform_environment("us-east-1"), **given})


def test_an_account_is_prepared_and_used(emulator, shop, monkeypatch):  # noqa: F811
    """REQ-031, REQ-027 SCN-027b, REQ-029 SCN-029a, REQ-032 SCN-032a: de la cuenta vacía al espejo de prod."""
    account = aws(emulator, "sts").get_caller_identity()["Account"]
    target = setup.Target("acme/shop", "repo:acme/shop", {"test": "1" * 12, "prod": account}, "a" * 40)
    setup.write(shop, setup.files_for(shop, proposal(), target))
    folder = shop / ".github/aetherdeploy/aws/prod"
    ok(runner(emulator).init(folder))
    ok(runner(emulator).apply(folder, auto_approve=True))
    again = ok(runner(emulator).plan(folder)).stdout
    assert "No changes." in again, again[-5000:]
    trust = aws(emulator, "iam").get_role(RoleName="aetherdeploy-shop-prod")["Role"]["AssumeRolePolicyDocument"]
    assert "repo:acme/shop:environment:prod" in json.dumps(trust)

    for env in ("prod", "release"):
        monkeypatch.setenv(variable_for("PAYMENTS_API_KEY", env), f"{VALUE}-{env}")
    state = deploy(emulator, shop, "prod", account)
    monkeypatch.setattr(mirror, "_client", lambda name, region: aws(emulator, name))
    assert mirror.database_exists("shop-prod", "us-east-1") and not mirror.database_exists("shop-release", "us-east-1")
    copy = deploy(emulator, shop, "release", account, copy_of="shop-prod")
    assert "shop-prod" in copy and "PAYMENTS" in state


def deploy(emulator, shop, env, account, copy_of=None) -> str:  # noqa: F811
    """Calculates a plan, keeps it, applies that one, and returns the state it leaves."""
    backend = AWSProvider().get_terraform_backend_config(env, "shop", account)
    keys = detect_secrets(shop)
    limit = f"arn:aws:iam::{account}:policy/aetherdeploy-shop-{env}-app"
    main_tf = TerraformGenerator().generate(proposal(), "shop", env, backend_config=backend, app_secrets=keys,
                                            copy_of=copy_of, permissions_boundary=limit)["main.tf"]
    folder = shop / ".aetherdeploy" / "terraform" / env
    folder.mkdir(parents=True)
    # Only the wait changes: the emulator runs no containers.
    (folder / "main.tf").write_text(main_tf.replace("= true\n\n  # A version that never", "= false\n\n  # A version that never"), encoding="utf-8")
    (folder / "secrets.tf").write_text(generate_secrets_tf("aws", keys, project_name="shop", environment=env), encoding="utf-8")
    (folder / "terraform.tfvars.json").write_text(json.dumps({"container_image": "shop@sha256:" + "a" * 64}))
    (folder / "backend.hcl").write_text(backend_file(backend) + "use_path_style = true\n", encoding="utf-8")

    async def run():
        with supplied(shop, proposal(), env):
            terraform = runner(emulator)
            ok(await terraform.init_streaming(folder))
            ok(await terraform.plan_streaming(folder, out="tfplan"))
        assert f"{VALUE}-{env}".encode() not in (folder / "tfplan").read_bytes()
        shown = ok(terraform.show_plan(folder, "tfplan")).stdout
        assert f"{VALUE}-{env}" not in shown
        with supplied(shop, proposal(), env):
            ok(await runner(emulator).apply_streaming(folder, plan="tfplan", auto_approve=True))
    asyncio.run(run())

    stored = {s["Name"]: s["ARN"] for s in aws(emulator, "secretsmanager").list_secrets()["SecretList"]}
    [name] = [n for n in stored if n == f"shop/{env}/payments_api_key"]
    assert aws(emulator, "secretsmanager").get_secret_value(SecretId=stored[name])["SecretString"] == f"{VALUE}-{env}"
    s3 = aws(emulator, "s3")
    state = s3.get_object(Bucket=backend["bucket"], Key=backend["key"])["Body"].read().decode()
    assert f"{VALUE}-{env}" not in state
    kept = [o["Key"] for o in s3.list_objects_v2(Bucket=backend["bucket"], Prefix=f"{env}/")["Contents"]]
    assert kept == [backend["key"]], "the lock is released"
    return state
