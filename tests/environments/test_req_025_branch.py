"""REQ-025 — La rama decide el entorno."""
from __future__ import annotations

import pytest
from typer.testing import CliRunner

from aetherdeploy.cli import app
from aetherdeploy.versions import why_not_from_here
from safety.conftest import generated, said

YES = {"type": "confirm", "value": True}


@pytest.mark.parametrize("scenario, branch", [("SCN-025a", "feature/total"), ("SCN-025b", "bugfix/total")])
def test_scn_025a_025b_a_working_branch_goes_to_feature(scenario, branch, repo, talk, controls, aws_credentials):
    """REQ-025 SCN-025a SCN-025b"""
    repo.branch(branch, "release/1.5.0")
    assert CliRunner().invoke(app, ["check-pr", "--head", branch, "--base", "release/1.5.0"]).exit_code == 0
    talk("deploy to feature", YES)
    assert [c for c in controls if c.startswith("terraform apply:feature")]


def test_scn_025c_a_release_goes_to_integration(repo, talk, controls, aws_credentials):
    """REQ-025 SCN-025c"""
    repo("switch", "-q", "release/1.5.0")
    talk("deploy to integration", YES)
    assert [c for c in controls if c.startswith("terraform apply:integration")]


@pytest.mark.parametrize("head", ["feature/total", "bugfix/total"])
@pytest.mark.parametrize("base", ["main", "master"])
def test_scn_025d_work_does_not_go_to_main(head, base):
    """REQ-025 SCN-025d"""
    result = CliRunner().invoke(app, ["check-pr", "--head", head, "--base", base])
    assert result.exit_code == 1 and "release/X.Y.Z" in result.output


@pytest.mark.parametrize("head, base, allowed", [
    ("release/1.5.0", "main", True), ("hotfix/1.4.1", "main", True), ("main", "release/1.5.0", True),
    ("release/new", "main", False), ("anything", "main", False), ("hotfix/1.4.1", "release/1.5.0", False)])
def test_scn_025d_every_other_pull_request(head, base, allowed):
    """REQ-025 SCN-025d"""
    assert (CliRunner().invoke(app, ["check-pr", "--head", head, "--base", base]).exit_code == 0) == allowed


def test_scn_025e_a_branch_never_reaches_prod(repo, talk, controls, aws_credentials):
    """REQ-025 SCN-025e"""
    repo.branch("feature/total", "release/1.5.0")
    told = said(talk("deploy to prod", YES))
    assert "vX.Y.Z" in told and "main" in told
    assert controls == [] and generated(repo.path) == []


def test_scn_025f_a_badly_written_version(repo, talk, controls, aws_credentials):
    """REQ-025 SCN-025f"""
    repo.branch("release/new", "main")
    told = said(talk("deploy to release", YES))
    assert "release/X.Y.Z" in told and controls == []


@pytest.mark.parametrize("branch, allowed", [
    ("main", set()), ("other", set()), ("feature/a", {"feature"}), ("bugfix/a", {"feature"}),
    ("release/1.6.0", {"integration", "release"}), ("hotfix/1.4.1", {"hotfix"}), ("release/01.2.3", set())])
def test_scn_025e_only_these_combinations(branch, allowed, repo):
    """REQ-025 SCN-025e"""
    if branch != "main":
        repo.branch(branch, "main")
    repo("tag", "-d", "v1.4.0")
    for env in ("feature", "integration", "release", "hotfix", "prod"):
        assert (why_not_from_here(repo.path, env) is None) == (env in allowed), env


def test_scn_025e_a_folder_without_git_is_refused(project, talk, controls, aws_credentials):
    """REQ-025 SCN-025e"""
    told = said(talk("deploy to prod", YES))
    assert "Git" in told and controls == []


def test_scn_025e_local_needs_no_branch(project):
    """REQ-025 SCN-025e"""
    assert why_not_from_here(project, "local") is None
