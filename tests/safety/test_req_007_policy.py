"""REQ-007 — Sin escáner no hay despliegue real."""
from __future__ import annotations

import json
import subprocess

import pytest

import aetherdeploy.policy.checker as checker

from .conftest import of_type, said

YES = {"type": "confirm", "value": True}


@pytest.fixture
def real_policy(controls, monkeypatch):
    """The controls of the harness, with the real policy gate and chosen scanners."""
    monkeypatch.setattr("aetherdeploy.agent.nodes.policy.run_policy_gate", checker.run_policy_gate)
    real_run, real_which = subprocess.run, checker.shutil.which

    def scanners(**outputs):
        monkeypatch.setattr(checker.shutil, "which", lambda name: f"/bin/{name}" if name in outputs else (
            None if name in ("checkov", "tfsec") else real_which(name)))

        def run(cmd, *args, **kwargs):
            if cmd[0] not in outputs:
                return real_run(cmd, *args, **kwargs)
            code, out = outputs[cmd[0]]
            if code == "timeout":
                raise subprocess.TimeoutExpired(cmd, 1)
            return subprocess.CompletedProcess(cmd, code, out, "")

        monkeypatch.setattr(checker.subprocess, "run", run)
    return scanners


CLEAN = json.dumps({"passed": 3, "failed": 0, "results": {"failed_checks": []}})
PORT_80 = json.dumps({"results": {"failed_checks": [
    {"check_id": "CKV_AWS_260", "check_name": "port 80 open", "resource": "aws_security_group.alb", "file_path": "/main.tf"}]}})


@pytest.mark.parametrize("env", ["prod", "hotfix", "feature"])
@pytest.mark.parametrize("disabled", ["", "1"])
def test_scn_007a_no_scanner_installed(talk, controls, terraform, aws_credentials, real_policy, monkeypatch, env, disabled):
    """REQ-007 SCN-007a"""
    monkeypatch.setenv("AETHER_POLICY_DISABLED", disabled)
    real_policy()
    events = talk(f"deploy to {env}", YES)
    assert "Checkov" in said(of_type(events, "error"))
    assert "build" not in controls and terraform.ran("apply") == []


@pytest.mark.parametrize("outcome", [(2, ""), (0, ""), (0, "not json"), (1, CLEAN), ("timeout", "")])
def test_scn_007b_the_scanner_fails(talk, controls, terraform, aws_credentials, real_policy, outcome):
    """REQ-007 SCN-007b"""
    real_policy(checkov=outcome)
    events = talk("deploy to prod", YES)
    assert of_type(events, "error")
    assert "build" not in controls and terraform.ran("apply") == []


@pytest.mark.parametrize("allowed", ["", "CKV_AWS_260"])
def test_scn_007c_port_80_blocks(talk, controls, terraform, aws_credentials, real_policy, monkeypatch, allowed):
    """REQ-007 SCN-007c"""
    monkeypatch.setenv("AETHER_ALLOW_POLICY", allowed)
    real_policy(checkov=(0, PORT_80))
    events = talk("deploy to prod", YES)
    error = said(of_type(events, "error"))
    assert "CKV_AWS_260" in error and "AETHER_ALLOW_POLICY" not in error
    assert terraform.ran("apply") == []


def test_a_clean_scan_deploys(talk, controls, terraform, aws_credentials, real_policy):
    """REQ-007 SCN-007a"""
    real_policy(checkov=(0, CLEAN))
    talk("deploy to prod", YES)
    assert terraform.ran("apply") == ["prod"]


def test_a_plan_shows_the_changes_even_with_findings(talk, controls, terraform, aws_credentials, real_policy):
    """REQ-007 SCN-007c"""
    real_policy(checkov=(0, PORT_80))
    talk("plan prod", YES)
    assert terraform.ran("plan") == ["prod"] and terraform.ran("apply") == []
