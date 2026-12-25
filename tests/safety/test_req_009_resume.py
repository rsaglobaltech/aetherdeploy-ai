"""REQ-009 — Una sesión guardada se reanuda."""
from __future__ import annotations

import json

from typer.testing import CliRunner

import aetherdeploy.agent.graph as graph_mod
from aetherdeploy.cli import app


def _paused_session(project, monkeypatch) -> str:
    monkeypatch.delenv(graph_mod._ENV_PERSIST_PATH, raising=False)
    stopped = CliRunner().invoke(
        app, ["deploy", "x", "-p", str(project), "--env", "prod", "--dry-run", "--persist"], input="")
    assert stopped.exit_code != 0
    monkeypatch.delenv(graph_mod._ENV_PERSIST_PATH, raising=False)
    records = json.loads(CliRunner().invoke(app, ["history", "-o", "json"]).output)
    assert len(records) == 1
    assert records[0]["last_step"] == "proposal_ready"
    assert records[0]["requested_action"] == "deploy"
    assert records[0]["project_path"] == str(project.resolve())
    assert records[0]["thread_id"] in stopped.output
    return records[0]["thread_id"]


def test_scn_009a_resume_continues_at_the_approval(terraform, project, monkeypatch):
    """REQ-009 SCN-009a"""
    thread = _paused_session(project, monkeypatch)
    result = CliRunner().invoke(app, ["resume", thread], input="y\n")
    assert result.exit_code == 0, result.output
    assert "Proposal: AWS" in result.output
    assert "Do you want to proceed" in result.output
    assert "deployed" in result.output


def test_scn_009a_resume_can_reject(terraform, project, monkeypatch):
    """REQ-009 SCN-009a"""
    thread = _paused_session(project, monkeypatch)
    result = CliRunner().invoke(app, ["resume", thread, "--reject"])
    assert result.exit_code == 0, result.output
    assert "rejected" in result.output
    assert terraform.calls == []
