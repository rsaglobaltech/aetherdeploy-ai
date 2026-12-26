"""REQ-037 — Una excepción de seguridad tiene motivo y fecha."""
from __future__ import annotations

import json
import subprocess
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

import aetherdeploy.policy.checker as checker
from aetherdeploy.machine import result_of
from aetherdeploy.models import DeploymentResult
from aetherdeploy.policy import exceptions
from aetherdeploy.terraform import plans

from .conftest import of_type, said
from .test_req_007_policy import real_policy  # noqa: F401 — fixture
from .test_req_036_images import deploy, match, real_images, registry  # noqa: F401 — fixtures

YES = {"type": "confirm", "value": True}
PUBLIC = json.dumps({"results": {"failed_checks": [
    {"check_id": "CKV_AWS_53", "check_name": "public", "resource": "aws_s3_bucket.a", "file_path": "/main.tf"}]}})
PORT_80 = PUBLIC.replace("CKV_AWS_53", "CKV_AWS_260")


def in_days(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


@pytest.fixture
def accept(project):
    def write(*entries):
        file = project / exceptions.FILE
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps([{"reason": "the fix breaks the login", "until": in_days(10), **e} for e in entries]), encoding="utf-8")
    return write


# --- images

@pytest.mark.parametrize("rule", ["CVE-2026-1", "cve-2026-1", "GHSA-aaaa"])
@pytest.mark.parametrize("days", [0, 10, 30])
def test_scn_037a_in_force(real_images, registry, project, accept, rule, days):  # noqa: F811
    """REQ-037 SCN-037a — Una excepción vigente"""
    real_images(match(aliases=["GHSA-aaaa"]))
    accept({"rule": rule, "until": in_days(days)})
    result = deploy(project, "release")
    assert result["current_step"] == "build_done" and registry == ["build", "push"]
    assert result["image_builds"]["release"]["exceptions"] == [
        {"rule": rule, "reason": "the fix breaks the login", "until": in_days(days)}]


def test_scn_037a_it_only_accepts_what_it_names(real_images, registry, project, accept):  # noqa: F811
    """REQ-037 SCN-037a"""
    real_images(match(), match("CVE-2026-2"))
    accept({"rule": "CVE-2026-1"})
    error = deploy(project, "release")["errors"][-1]
    assert "CVE-2026-2" in error and "CVE-2026-1 " not in error and "push" not in registry


def test_scn_037a_the_plan_and_the_result_show_it(project):
    """REQ-037 SCN-037a"""
    from aetherdeploy.agent.nodes.execution import risks_of
    one = {"rule": "CVE-2026-1", "reason": "the fix breaks the login", "until": "2027-01-05"}
    other = {**one, "rule": "CKV_AWS_53"}
    state = {"project_path": str(project), "target_environments": ["release"],
             "image_builds": {"release": {"exceptions": [one], "pending_vulnerabilities": 3}},
             "policy_results": {"release": {"exceptions": [other]}},
             "deployment_result": DeploymentResult(success=True, environments={"release": {"success": True}})}
    version = SimpleNamespace(number="1.5.0", commit="a" * 40)
    shown = plans.summary("release", version, {k: [] for k in ("create", "change", "replace", "destroy")}, "$1", risks_of(state, "release")["told"])
    for text in ("CVE-2026-1", "CKV_AWS_53", "the fix breaks the login", "2027-01-05", "without a fix: 3"):
        assert text in shown
    its = result_of(state)["environments"][0]
    assert its["exceptions"] == [other, one] and its["pending_vulnerabilities"] == 3


def test_scn_037b_expired(real_images, registry, project, accept):  # noqa: F811
    """REQ-037 SCN-037b — Una excepción caducada"""
    real_images(match())
    accept({"rule": "CVE-2026-1", "until": in_days(-1)})
    result = deploy(project, "release")
    assert result["current_step"] == "build_error" and "push" not in registry
    assert f"expired on {in_days(-1)}" in result["errors"][-1]


def test_scn_037b_expired_and_no_longer_needed(real_images, registry, project, accept):  # noqa: F811
    """REQ-037 SCN-037b"""
    real_images()
    accept({"rule": "CVE-2026-1", "until": in_days(-1)})
    assert deploy(project, "release")["current_step"] == "build_done"


# --- the infrastructure, and the file itself, for every channel

def test_scn_037a_a_rule_of_the_infrastructure(talk, controls, terraform, aws_credentials, real_policy, accept):  # noqa: F811
    """REQ-037 SCN-037a"""
    real_policy(checkov=(0, PUBLIC))
    accept({"rule": "CKV_AWS_53"})
    talk("deploy to feature", YES)
    assert terraform.ran("apply") == ["feature"]


def test_scn_037b_an_expired_rule_of_the_infrastructure(talk, controls, terraform, aws_credentials, real_policy, accept):  # noqa: F811
    """REQ-037 SCN-037b"""
    real_policy(checkov=(0, PUBLIC))
    accept({"rule": "CKV_AWS_53", "until": in_days(-1)})
    error = said(of_type(talk("deploy to feature", YES), "error"))
    assert "CKV_AWS_53" in error and f"expired on {in_days(-1)}" in error and terraform.ran("apply") == []


@pytest.mark.parametrize("entry,told", [
    ({"rule": "CVE-2026-1", "reason": " "}, "CVE-2026-1 has no reason"),
    ({"rule": "CVE-2026-1", "until": in_days(31)}, "more than 30 days"),
    ({"rule": "CVE-2026-1", "until": ""}, "CVE-2026-1 needs a date"),
    ({"rule": ""}, "without a rule"),
])
def test_scn_037c_not_a_valid_exception(talk, controls, terraform, aws_credentials, accept, entry, told):
    """REQ-037 SCN-037c — Una excepción sin motivo"""
    accept(entry)
    assert told in said(of_type(talk("deploy to feature", YES), "error"))
    assert "build" not in controls and terraform.ran("apply") == []


def test_scn_037c_a_broken_file(talk, controls, terraform, aws_credentials, project, accept):
    """REQ-037 SCN-037c"""
    accept()
    for text in ("{", '{"rule": "x"}', "[1]"):
        (project / exceptions.FILE).write_text(text)
        assert "cannot be read" in said(of_type(talk("deploy to feature", YES), "error"))
    assert terraform.ran("apply") == []


@pytest.mark.parametrize("env", ["feature", "prod"])
def test_scn_037d_the_variable_is_not_enough(talk, controls, terraform, aws_credentials, real_policy, monkeypatch, env):  # noqa: F811
    """REQ-037 SCN-037d — La variable de entorno ya no basta"""
    monkeypatch.setenv("AETHER_ALLOW_POLICY", "CKV_AWS_53")
    real_policy(checkov=(0, PUBLIC))
    error = said(of_type(talk(f"deploy to {env}", YES), "error"))
    assert exceptions.FILE in error and "AETHER_ALLOW_POLICY is not accepted" in error
    assert "build" not in controls and terraform.ran("apply") == []


def test_scn_037e_what_is_never_allowed(talk, controls, terraform, aws_credentials, real_policy, accept):  # noqa: F811
    """REQ-037 SCN-037e — Lo que nunca se permite"""
    real_policy(checkov=(0, PORT_80))
    accept({"rule": "CKV_AWS_260"})
    assert "CKV_AWS_260" in said(of_type(talk("deploy to feature", YES), "error"))
    assert terraform.ran("apply") == []


@pytest.mark.parametrize("tool,run", [("checkov", checker.run_checkov), ("tfsec", checker.run_tfsec)])
def test_scn_037e_a_scanner_is_not_told_what_to_skip(tmp_path, monkeypatch, tool, run):
    """REQ-037 SCN-037e: ni un fichero, ni un comentario, ni una variable lo hacen callar."""
    (tmp_path / "main.tf").write_text('#checkov:skip=CKV_AWS_260:no\n#tfsec:ignore:aws-x\nresource "a" "b" {}\n')
    (tmp_path / ".checkov.yaml").write_text("skip-check: [CKV_AWS_260]\n")
    monkeypatch.setenv("CKV_SKIP_CHECK", "CKV_AWS_260")
    seen = {}

    def fake(cmd, *, cwd, env, **_):
        seen.update(files={p.name: p.read_text() for p in cwd.iterdir()}, env=env, folder=cwd)
        return subprocess.CompletedProcess(cmd, 0, "{}", "")
    monkeypatch.setattr(checker.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(checker.subprocess, "run", fake)
    assert run(tmp_path).tools_run == [tool]
    assert list(seen["files"]) == ["main.tf"] and 'resource "a" "b" {}' in seen["files"]["main.tf"]
    assert "checkov:skip" not in seen["files"]["main.tf"] and "tfsec:ignore" not in seen["files"]["main.tf"]
    assert "CKV_SKIP_CHECK" not in seen["env"] and seen["folder"] != tmp_path


def test_scn_037e_nor_by_a_personal_file(tmp_path, monkeypatch):
    """REQ-037 SCN-037e: Checkov siempre lee el de la carpeta personal."""
    monkeypatch.setattr(checker.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(checker.Path, "home", lambda: tmp_path)
    (tmp_path / ".checkov.yaml").write_text("skip-check: [CKV_AWS_260]\n")
    assert "could hide findings" in checker.run_checkov(tmp_path).raw_failures[0]
