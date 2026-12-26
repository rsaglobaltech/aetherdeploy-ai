"""REQ-010 — Promover genera y controla prod."""
from __future__ import annotations

from typer.testing import CliRunner

from aetherdeploy.cli import app

from .conftest import generated, of_type, said

YES = {"type": "confirm", "value": True}


def controls_ran_before_apply(order: list[str]) -> bool:
    head = order[: order.index("terraform apply:prod")]
    tail = head[len(head) - head[::-1].index("secrets") - 1:]
    return [s for s in tail if not s.startswith("terraform")] == [
        "secrets", "policy:prod", "cost", "preflight", "build"]


def test_scn_010a_approved_promotion(talk, controls, aws_credentials, project):
    """REQ-010 SCN-010a"""
    events = talk("deploy to release", YES, {"type": "promote", "value": True})
    assert of_type(events, "waiting_promotion")
    assert generated(project) == ["prod", "release"]
    assert controls_ran_before_apply(controls)


def test_scn_010a_cli(controls, aws_credentials, project):
    """REQ-010 SCN-010a"""
    result = CliRunner().invoke(app, ["deploy", "x", "-p", str(project), "--env", "release"], input="y\ny\n")
    assert result.exit_code == 0, result.output
    assert controls_ran_before_apply(controls)


def test_scn_010b_rejected_promotion(talk, controls, aws_credentials, project):
    """REQ-010 SCN-010b"""
    talk("deploy to release", YES, {"type": "promote", "value": False})
    assert generated(project) == ["release"]
    assert "terraform apply:prod" not in controls


def test_scn_010c_feature_is_not_promoted(talk, controls, aws_credentials, project):
    """REQ-010 SCN-010c"""
    events = talk("deploy to feature", YES, {"type": "promote", "value": True})
    assert not of_type(events, "waiting_promotion")
    assert "release or hotfix" in said(events)
    assert generated(project) == ["feature"] and "terraform apply:prod" not in controls
