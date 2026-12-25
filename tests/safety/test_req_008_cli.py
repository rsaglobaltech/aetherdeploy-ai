"""REQ-008 — La CLI termina deploy y destroy."""
from __future__ import annotations

from typer.testing import CliRunner

from aetherdeploy.cli import app

from .conftest import deployed


def test_scn_008a_dry_run_finishes(terraform, project):
    """REQ-008 SCN-008a"""
    result = CliRunner().invoke(
        app, ["deploy", "deploy", "-p", str(project), "--env", "prod", "--dry-run"], input="y\n")
    assert result.exit_code == 0, result.output
    for step in ("analysis_done", "proposal_ready", "deployed"):
        assert step in result.output
    assert terraform.calls == []


def test_scn_008b_a_failed_deploy_is_visible(controls, terraform, aws_credentials, project):
    """REQ-008 SCN-008b"""
    terraform.fail_apply = True
    result = CliRunner().invoke(app, ["deploy", "x", "-p", str(project), "--env", "prod"], input="y\n")
    assert result.exit_code != 0
    assert "apply failed" in result.output


def test_scn_008b_a_folder_without_project_is_a_failure(terraform, tmp_path_factory):
    """REQ-008 SCN-008b"""
    empty = tmp_path_factory.mktemp("empty")
    result = CliRunner().invoke(app, ["deploy", "x", "-p", str(empty), "--env", "prod", "--dry-run"])
    assert result.exit_code != 0


def test_scn_008_destroy_finishes(terraform, project):
    """REQ-008 SCN-008a"""
    deployed(project, "prod")
    result = CliRunner().invoke(app, ["destroy", "-p", str(project), "--env", "prod"], input="prod\n")
    assert result.exit_code == 0, result.output


def test_scn_008b_destroy_of_nothing_generated_fails(terraform, project):
    """REQ-008 SCN-008b"""
    deployed(project, "prod")
    result = CliRunner().invoke(app, ["destroy", "-p", str(project), "--env", "hotfix"], input="hotfix\n")
    assert result.exit_code != 0
    assert terraform.ran("destroy") == []
