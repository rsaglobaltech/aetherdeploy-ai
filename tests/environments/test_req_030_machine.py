"""REQ-030 — Sin una persona delante, termina con un resultado. Y REQ-006 sin aprobación."""
from __future__ import annotations

import json

import pytest
import typer
from typer.testing import CliRunner

import aetherdeploy.agent.nodes.policy as policy_mod
from aetherdeploy.cli import app
from aetherdeploy.policy.checker import Finding, PolicyReport, PolicyResult

from .test_req_028_version import validated  # noqa: F401 — fixture

SECRET = "wJalrXUtnFEMIsecret"


@pytest.fixture(autouse=True)
def nobody(monkeypatch):
    """Any question is a failure."""
    def asked(*args, **_):
        raise AssertionError(f"it asked: {args}")
    monkeypatch.setattr(typer, "prompt", asked)
    monkeypatch.setattr(typer, "confirm", asked)


def run(repo, *args):
    result = CliRunner().invoke(app, [*args, "-p", str(repo.path), "--non-interactive"])
    return result, json.loads(result.output.strip().splitlines()[-1])


@pytest.mark.parametrize("env, branch", [("prod", "main"), ("release", "release/1.5.0")])
def test_scn_030a_a_decision_is_missing(env, branch, repo, cloud):
    """REQ-030 SCN-030a"""
    repo("switch", "-q", branch)
    result, told = run(repo, "deploy", "x", "--env", env)
    assert result.exit_code != 0 and not told["success"]
    assert "plan" in told["errors"][0] and "--plan-only" in told["errors"][0]
    assert cloud.controls == [] and cloud.builds == [] and not (repo.path / ".aetherdeploy").exists()


@pytest.mark.parametrize("args", [(), ("--env", "production"), ("--env", "feature", "--provider", "x"), ("--env", "feature", "--plan-only")])
def test_scn_030a_a_wrong_request(args, repo, cloud):
    """REQ-030 SCN-030a"""
    result, told = run(repo, "deploy", "x", *args)
    assert result.exit_code != 0 and told["errors"] and cloud.controls == []


def test_scn_030a_without_credentials(repo, cloud, monkeypatch):
    """REQ-030 SCN-030a"""
    monkeypatch.delenv("AWS_ACCESS_KEY_ID")
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY")
    repo.branch("feature/a", "release/1.5.0")
    result, told = run(repo, "deploy", "x", "--env", "feature")
    assert result.exit_code == 1 and "credentials" in told["errors"][0].lower() and cloud.applied == {}


def test_scn_030b_the_result_can_be_read(repo, cloud, terraform, monkeypatch, tmp_path):
    """REQ-030 SCN-030b, REQ-006 SCN-006f"""
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", SECRET)
    monkeypatch.setattr("aetherdeploy.agent.nodes.execution.check_endpoints", healthy)
    terraform.outputs = {"app_url": {"value": f"https://a.example/?k={SECRET}"}}
    repo.branch("feature/a", "release/1.5.0")
    file = tmp_path / "result.json"
    result, told = run(repo, "deploy", "x", "--env", "feature", "--result-file", str(file))
    assert result.exit_code == 0, result.output
    [env] = told["environments"]
    assert told["success"] and env["environment"] == "feature" and env["success"] and env["deployed"]
    assert env["address"].startswith("https://a.example") and env["version"] == repo("rev-parse", "HEAD")[:12]
    assert SECRET not in json.dumps(told) and json.loads(file.read_text(encoding="utf-8")) == told
    assert cloud.controls.index("policy:" + next(iter(cloud.applied))) < len(cloud.controls) - 1


async def healthy(endpoints, **_):
    from types import SimpleNamespace
    return SimpleNamespace(ok=True, any_probed=False, checks=[], summary=lambda: "")


@pytest.mark.parametrize("env, branch", [("feature", "feature/a"), ("integration", "release/1.4.0")])
def test_scn_006f_006g_a_control_still_stops_it(env, branch, repo, cloud, monkeypatch):
    """REQ-006 SCN-006f SCN-006g, REQ-030 SCN-030b"""
    repo.branch(branch, "main")
    result, told = run(repo, "deploy", "x", "--env", env)
    assert result.exit_code == 0, result.output
    applied = next(c for c in cloud.controls if c.startswith("terraform apply"))
    before = cloud.controls[:cloud.controls.index(applied)]
    assert [c.split(":")[0] for c in before if not c.startswith("terraform")] == ["secrets", "policy", "cost", "preflight"]

    cloud.controls.clear()
    monkeypatch.setattr(policy_mod, "run_policy_gate", lambda *_, **__: PolicyResult(
        blocked=True, blocked_by=[Finding("CKV_AWS_260", "CRITICAL", "open", "aws_lb.main", "main.tf")],
        report=PolicyReport(tools_run=["checkov"])))
    result, told = run(repo, "deploy", "x", "--env", env)
    assert result.exit_code == 1 and not told["success"] and "Policy gate blocked: " + env in told["errors"][0]
    assert not [c for c in cloud.controls if c.startswith("terraform apply")]


def test_scn_030b_a_failed_deployment(repo, cloud, terraform):
    """REQ-030 SCN-030b"""
    terraform.fail_apply = True
    repo.branch("feature/a", "release/1.5.0")
    result, told = run(repo, "deploy", "x", "--env", "feature")
    assert result.exit_code == 1 and not told["success"] and not told["environments"][0]["deployed"]
    assert "apply failed" in told["errors"][0]


def test_scn_030b_an_unexpected_failure(repo, cloud, monkeypatch):
    """REQ-030 SCN-030b"""
    monkeypatch.setattr("aetherdeploy.cli.build_graph", lambda: 1 / 0)
    result, told = run(repo, "deploy", "x", "--env", "local")
    assert result.exit_code == 1 and "division" in told["errors"][0]


def test_scn_030b_plan_and_apply(validated, cloud):  # noqa: F811
    """REQ-030 SCN-030b, REQ-029 SCN-029f"""
    validated("tag", "v1.6.0")
    result, told = run(validated, "deploy", "x", "--env", "prod", "--plan-only")
    [env] = told["environments"]
    assert result.exit_code == 0 and told["success"] and not env["deployed"] and "v1.6.0" in env["summary"]
    result, told = run(validated, "apply", env["plan"], "--env", "prod")
    assert result.exit_code == 0 and told["environments"][0]["deployed"] and told["environments"][0]["version"] == "1.6.0"
    assert told["environments"][0]["image"] == cloud.builds[0]
    assert "destroy --env release" in str(told["notes"])


def test_scn_030a_an_unknown_plan(validated, cloud):  # noqa: F811
    """REQ-030 SCN-030a"""
    validated("tag", "v1.6.0")
    result, told = run(validated, "apply", "0" * 64, "--env", "prod")
    assert result.exit_code == 1 and "no plan" in told["errors"][0] and "prod" not in cloud.applied


def test_scn_030a_terraform_does_not_ask(tmp_path):
    """REQ-030 SCN-030a"""
    import asyncio
    import sys

    from aetherdeploy.terraform.runner import TerraformRunner
    code = "import sys; print(repr(sys.stdin.read()))"
    done = asyncio.run(TerraformRunner(binary=sys.executable, timeout=5)._run_streaming_async(["-c", code], tmp_path))
    assert done.stdout == "''"


@pytest.mark.parametrize("typed, destroyed", [("integration", True), ("prod", False), ("", False)])
def test_scn_026c_integration_is_destroyed_with_its_name(typed, destroyed, repo, cloud, terraform):
    """REQ-026 SCN-026c, REQ-002"""
    repo("switch", "-q", "release/1.5.0")
    run(repo, "deploy", "x", "--env", "integration")
    result = CliRunner().invoke(app, ["destroy", "-p", str(repo.path), "--env", "integration", "--confirm", typed])
    assert (result.exit_code == 0) == destroyed
    assert terraform.ran("destroy") == (["integration-1-5-0"] if destroyed else [])
