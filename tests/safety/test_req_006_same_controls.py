"""REQ-006 — Todos los canales pasan por los mismos controles."""
from __future__ import annotations

import pytest
from typer.testing import CliRunner

import aetherdeploy.agent.nodes.policy as policy_mod
from aetherdeploy.cli import app
from aetherdeploy.policy.checker import Finding, PolicyReport, PolicyResult
from aetherdeploy.sdk import AetherDeploy

from .conftest import generated, of_type, said

YES = {"type": "confirm", "value": True}
NO = {"type": "confirm", "value": False}


def expected(env: str) -> list[str]:
    return ["secrets", f"policy:{env}", "cost", "preflight", "build"]


def before_apply(order: list[str], env: str) -> list[str]:
    head = order[: order.index(f"terraform apply:{env}")]
    return [step for step in head if not step.startswith("terraform")]


@pytest.mark.parametrize("env", ["prod", "hotfix", "feature"])
def test_scn_006a_conversation(talk, controls, aws_credentials, env):
    """REQ-006 SCN-006a"""
    talk(f"deploy to {env}", YES)
    assert before_apply(controls, env) == expected(env)


def test_scn_006a_slash_deploy_after_the_analysis(talk, controls, aws_credentials):
    """REQ-006 SCN-006a"""
    events = talk("/init", "/deploy prod")
    assert "terraform apply:prod" not in controls
    assert of_type(events, "waiting_confirmation")
    talk("/init", "/deploy prod", YES)
    assert before_apply(controls, "prod") == expected("prod")


def test_scn_006a_slash_deploy_repeats_the_controls_of_an_approved_proposal(talk, controls, aws_credentials):
    """REQ-006 SCN-006a"""
    talk("deploy to prod", YES, "/deploy")
    assert controls.count("terraform apply:prod") == 2
    assert controls.count("policy:prod") == 2


def test_scn_006a_an_approved_plan_does_not_approve_a_deploy(talk, controls, aws_credentials):
    """REQ-006 SCN-006a"""
    talk("plan prod", YES, "/deploy")
    assert "terraform plan:prod" in controls
    assert "terraform apply:prod" not in controls


def test_a_rejected_proposal_is_not_applied(talk, controls, aws_credentials):
    """REQ-006 SCN-006a"""
    talk("deploy to prod", NO)
    talk("deploy to prod", {"type": "promote", "value": True})
    assert "terraform apply:prod" not in controls


def test_scn_006a_cli_and_sdk_follow_the_same_path(controls, aws_credentials, project):
    """REQ-006 SCN-006a"""
    result = CliRunner().invoke(app, ["deploy", "deploy", "-p", str(project), "--env", "hotfix"], input="y\n")
    assert result.exit_code == 0, result.output
    assert before_apply(controls, "hotfix") == expected("hotfix")


async def test_scn_006a_sdk(controls, aws_credentials, project):
    """REQ-006 SCN-006a"""
    async def approve(_proposal):
        return True

    result = await AetherDeploy().deploy(project=str(project), environments=["prod"], on_proposal=approve)
    assert result.success
    assert before_apply(controls, "prod") == expected("prod")


def test_scn_006b_a_failed_control_stops_the_deployment(talk, controls, terraform, aws_credentials, monkeypatch):
    """REQ-006 SCN-006b"""
    finding = Finding("CKV_AWS_19", "critical", "public bucket", "aws_s3_bucket.app", "main.tf")
    monkeypatch.setattr(policy_mod, "run_policy_gate", lambda *a, **k: PolicyResult(
        blocked=True, blocked_by=[finding], report=PolicyReport(findings=[finding], tools_run=["checkov"])))
    events = talk("deploy to hotfix", YES)
    assert terraform.ran("apply") == []
    assert "CKV_AWS_19" in said(of_type(events, "error"))
    assert of_type(events, "deployment_complete") == []


def test_scn_006c_hotfix_asks_for_credentials(talk, controls, project):
    """REQ-006 SCN-006c"""
    events = talk("deploy to hotfix", YES)
    assert "AWS_ACCESS_KEY_ID" in of_type(events, "waiting_credentials")[0]["fields"]
    assert generated(project) == [] and controls == []


def test_scn_006c_cli_stops_without_credentials(controls, project):
    """REQ-006 SCN-006c"""
    result = CliRunner().invoke(app, ["deploy", "x", "-p", str(project), "--env", "hotfix"], input="y\n")
    assert result.exit_code != 0 and "AWS_ACCESS_KEY_ID" in result.output
    assert generated(project) == [] and controls == []


async def test_scn_006d_sdk_without_approval_applies_nothing(controls, aws_credentials, project):
    """REQ-006 SCN-006d"""
    result = await AetherDeploy().deploy(project=str(project), environments=["prod"])
    assert not result.success
    assert controls == [] and generated(project) == []


async def test_scn_006c_feature_keeps_its_state_like_prod(monkeypatch, project):
    """REQ-006 SCN-006c: a real environment never keeps its state only on one machine."""
    from types import SimpleNamespace

    import aetherdeploy.agent.nodes.generation as generation
    from aetherdeploy.models import ArchitectureProposal

    monkeypatch.setattr(generation, "get_config", lambda: SimpleNamespace(state_backend="remote"))
    monkeypatch.setattr(generation, "ensure_state_backend", lambda _backend: SimpleNamespace(
        to_dict=dict, skipped_reason="test", errors=[], ok=True))
    await generation.generation_node({
        "project_path": str(project), "target_environments": ["local", "feature"],
        "architecture_proposal": ArchitectureProposal(provider="aws", region="us-east-1")})
    folder = project / ".aetherdeploy" / "terraform"
    assert 'backend "s3"' in (folder / "feature" / "main.tf").read_text()
    assert 'backend "s3"' not in (folder / "local" / "main.tf").read_text()
