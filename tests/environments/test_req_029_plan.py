"""REQ-029 — Se aplica el plan aprobado."""
from __future__ import annotations

import json
import re

import pytest
from typer.testing import CliRunner

import aetherdeploy.terraform.plans as plans
from aetherdeploy.cli import app
from aetherdeploy.sdk import AetherDeploy
from aetherdeploy.terraform.runner import TerraformRunner
from safety.conftest import of_type, said

from .test_req_028_version import validated  # noqa: F401 — fixture

YES, NO = {"type": "confirm", "value": True}, {"type": "confirm", "value": False}
SHOWN = {"resource_changes": [
    {"address": "aws_vpc.main", "change": {"actions": ["create"], "after": {"password": "hunter2-secret"}}},
    {"address": "aws_lb.main", "change": {"actions": ["update"]}},
    {"address": 'aws_subnet.a["x"]', "change": {"actions": ["delete", "create"]}},
    {"address": "aws_sqs_queue.old", "change": {"actions": ["delete"]}},
    {"address": "aws_iam_role.same", "change": {"actions": ["no-op"]}}]}


def run(repo, *args):
    return CliRunner().invoke(app, [*args, "-p", str(repo.path)], input="")


@pytest.fixture
def tagged(validated):  # noqa: F811
    validated("tag", "v1.6.0")
    return validated


@pytest.fixture
def planned(tagged) -> str:
    """The name of a plan of v1.6.0 for prod, calculated by another process."""
    result = run(tagged, "deploy", "x", "--env", "prod", "--plan-only")
    assert result.exit_code == 0, result.output
    return re.search(r"apply ([0-9a-f]{64}) --env prod", result.output).group(1)


def applied(terraform) -> list[str]:
    return terraform.applied_plans[1:]  # the first one was release's


def test_scn_029a_the_approved_plan_and_no_other(tagged, planned, terraform, cloud):
    """REQ-029 SCN-029a (El plan aprobado)"""
    folder = tagged.path / ".aetherdeploy" / "terraform" / "prod"
    assert not (folder / plans.PLAN_FILE).exists(), "a plan may hold secrets"
    for file in folder.iterdir():  # another machine: nothing of the first one is left
        file.unlink()
    calculated, builds = terraform.planned, len(cloud.builds)
    result = run(tagged, "apply", planned, "--env", "prod")
    assert result.exit_code == 0, result.output
    assert applied(terraform) == [f"plan {calculated}"]
    assert terraform.planned == calculated and len(cloud.builds) == builds
    assert "v1.6.0 is in prod" in result.output and not (folder / plans.PLAN_FILE).exists()


async def test_scn_029a_terraform_receives_the_file(monkeypatch, tmp_path):
    """REQ-029 SCN-029a"""
    ran = []

    async def capture(self, args, workdir, on_line=None):
        ran.append(args)
    monkeypatch.setattr(TerraformRunner, "_run_streaming_async", capture)
    await TerraformRunner().plan_streaming(tmp_path, out="tfplan")
    await TerraformRunner().apply_streaming(tmp_path, plan="tfplan")
    assert ran == [["plan", "-no-color", "-out=tfplan"], ["apply", "-no-color", "tfplan"]]


def test_scn_029a_the_conversation_asks_for_the_plan(validated, talk, terraform, cloud):  # noqa: F811
    """REQ-029 SCN-029a"""
    validated("tag", "v1.6.0")
    events = talk("deploy to prod", YES)
    assert [e["message"] for e in of_type(events, "waiting_confirmation")][-1] == "Do you want to apply exactly this plan in prod?"
    assert "prod" not in cloud.applied

    assert "aetherdeploy apply" in said(talk("deploy to prod", YES, NO)) and "prod" not in cloud.applied
    talk("deploy to prod", YES, YES)
    assert applied(terraform) == [f"plan {terraform.planned}"]


async def test_scn_029a_the_sdk_needs_on_plan(tagged, terraform, cloud):
    """REQ-029 SCN-029a"""
    async def yes(_):
        return True
    call = {"project": str(tagged.path), "environments": ["prod"], "on_proposal": yes}
    assert not (await AetherDeploy().deploy(**call)).success and "prod" not in cloud.applied
    assert (await AetherDeploy().deploy(**call, on_plan=yes)).success and "prod" in cloud.applied


def test_scn_029b_the_environment_changed(tagged, planned, terraform, cloud):
    """REQ-029 SCN-029b (El entorno cambió)"""
    run_before = terraform._run

    def stale(command, tf_dir):
        done = run_before(command, tf_dir)
        if command == "apply":
            done.ok, done.stderr = False, "Error: Saved plan is stale\n\nThe given plan file can no longer be applied"
        return done

    terraform._run = stale
    result = run(tagged, "apply", planned, "--env", "prod")
    assert result.exit_code == 1 and "changed after calculating the plan" in result.output
    assert "Calculate another plan" in " ".join(result.output.split())


@pytest.mark.parametrize("hours, accepted", [(23.9, True), (24.1, False)])
def test_scn_029c_an_old_plan(hours, accepted, tagged, planned, terraform, monkeypatch):
    """REQ-029 SCN-029c (El plan caducó)"""
    now = plans.time.time() + hours * 3600
    monkeypatch.setattr(plans.time, "time", lambda: now)
    result = run(tagged, "apply", planned, "--env", "prod")
    assert (result.exit_code == 0) == accepted and bool(applied(terraform)) == accepted
    assert accepted or "24 hours" in result.output


def test_scn_029d_a_modified_plan(tagged, planned, terraform):
    """REQ-029 SCN-029d (El plan no es el aprobado)"""
    file = tagged.path / ".aetherdeploy" / "plans" / "prod" / f"{planned}.zip"
    file.write_bytes(file.read_bytes() + b"x")
    result = run(tagged, "apply", planned, "--env", "prod")
    assert result.exit_code == 1 and "does not match" in result.output and applied(terraform) == []


@pytest.mark.parametrize("name, env", [("0" * 64, "prod"), ("../release/x", "prod"), (None, "release")])
def test_scn_029d_a_plan_that_is_not_there(name, env, tagged, planned, terraform):
    """REQ-029 SCN-029d: ni otro nombre ni otro entorno."""
    if env == "release":
        tagged("switch", "-q", "release/1.6.0")
        tagged("merge", "-q", "--ff-only", "main")
    result = run(tagged, "apply", name or planned, "--env", env)
    assert result.exit_code == 1 and "Nothing was changed" in result.output and applied(terraform) == []


def test_scn_029d_a_plan_of_other_code(repo, talk, cloud, terraform):
    """REQ-029 SCN-029d"""
    repo.branch("release/1.6.0", "main")
    result = run(repo, "deploy", "x", "--env", "release", "--plan-only")
    name = re.search(r"apply ([0-9a-f]{64})", result.output).group(1)
    repo.commit("later")
    result = run(repo, "apply", name, "--env", "release")
    assert result.exit_code == 1 and "the code here" in result.output and terraform.applied_plans == []


def test_scn_029e_what_the_person_reads(tagged, terraform, cloud):
    """REQ-029 SCN-029e (Lo que lee la persona)"""
    terraform.outputs = SHOWN
    told = run(tagged, "deploy", "x", "--env", "prod", "--plan-only").output
    assert "v1.6.0" in told and "create 1, change 1, replace 1, destroy 1" in told and "Cost: ~$" in told
    for line in ("destroy: aws_sqs_queue.old", 'replace: aws_subnet.a["x"]', "change: aws_lb.main", "create: aws_vpc.main"):
        assert line in told
    assert "hunter2" not in told and "aws_iam_role.same" not in told


def test_scn_029e_the_log_has_no_values(monkeypatch, tmp_path):
    """REQ-029 SCN-029e: ``terraform show`` devuelve los valores del plan."""
    import aetherdeploy.terraform.runner as runner_mod
    logged = []
    monkeypatch.setattr(runner_mod, "log_event", lambda *a, **k: logged.append(k))
    assert "hunter2" in TerraformRunner(binary="echo").show_plan(tmp_path, "hunter2").stdout
    assert "hunter2" not in json.dumps([entry.get("stdout") for entry in logged])


def test_scn_029f_the_tag_only_calculates(tagged, planned, terraform, cloud):
    """REQ-029 SCN-029f (Crear el tag no despliega)"""
    assert applied(terraform) == [] and "prod" not in cloud.applied
    assert "terraform apply:prod" not in cloud.controls
    before_plan = cloud.controls[:cloud.controls.index("terraform plan:prod")]
    assert "policy:prod" in before_plan, "the controls ran before the person reads the plan"


def test_scn_029a_a_session_can_be_resumed(tagged, terraform, cloud, monkeypatch):
    """REQ-029 SCN-029a: la aprobación puede llegar en otra sesión."""
    result = CliRunner().invoke(app, ["deploy", "x", "--env", "prod", "-p", str(tagged.path), "--persist"], input="y\n")
    thread = re.search(r"Session: (\S+)", result.output).group(1)
    assert applied(terraform) == []
    result = CliRunner().invoke(app, ["resume", thread, "--approve"])
    assert result.exit_code == 0, result.output
    assert len(applied(terraform)) == 1
