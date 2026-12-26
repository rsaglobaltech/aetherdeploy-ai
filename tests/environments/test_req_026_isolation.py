"""REQ-026 — Cada rama de trabajo tiene su propio entorno."""
from __future__ import annotations

import re

import pytest
from typer.testing import CliRunner

from aetherdeploy.cli import app
from aetherdeploy.projects import environment_label, resource_project, terraform_folder
from cloud.conftest import WITH_DATABASE, propose
from aetherdeploy.terraform.generator import TerraformGenerator
from safety.conftest import generated

YES = {"type": "confirm", "value": True}
LONG = "feature/a-very-long-description-of-what-this-branch-does-for-the-customer"


def test_scn_026a_two_branches_share_nothing(repo, talk, controls, aws_credentials):
    """REQ-026 SCN-026a"""
    for branch in ("feature/a", "feature/b"):
        repo.branch(branch, "release/1.5.0")
        talk("deploy to feature", YES)
    folders = generated(repo.path)
    applied = [c.split(":")[1] for c in controls if c.startswith("terraform apply")]
    assert len(folders) == 2 and sorted(applied) == folders
    names = [re.search(r'variable "environment"\s*{ default = "(.*?)"',
                       (terraform_folder(repo.path, "feature", b) / "main.tf").read_text(encoding="utf-8")).group(1)
             for b in ("feature/a", "feature/b")]
    assert len(set(names)) == 2 and sorted(names) == folders


@pytest.mark.parametrize("project", ["shop", "a-really-long-project-name-for-a-shop", "my.shop", "2shops", "Mi Tienda"])
def test_scn_026b_aws_accepts_the_names(project, tmp_path):
    """REQ-026 SCN-026b"""
    folder = tmp_path / project
    folder.mkdir()
    branches = [LONG + "-one", LONG + "-two", "feature/ñandú_#1", "feature/x"]
    labels = [environment_label(folder, "feature", b) for b in branches]
    labels += [environment_label(folder, "integration", b) for b in ("release/1.5.0", "release/10.20.300")]
    names = [f"{resource_project(folder, label)}-{label}" for label in labels + ["hotfix", "release", "prod"]]
    assert len(set(names)) == len(names)
    for name in names:
        assert re.fullmatch(r"[a-z](-?[a-z0-9])*", name) and len(name) <= 32, name


def test_scn_026b_long_projects_do_not_collide(tmp_path):
    """REQ-026 SCN-026b"""
    a, b = tmp_path / ("shop" * 10 + "a"), tmp_path / ("shop" * 10 + "b")
    a.mkdir(), b.mkdir()
    assert resource_project(a, "prod") != resource_project(b, "prod")


def destroy(repo, *args):
    return CliRunner().invoke(app, ["destroy", "-p", str(repo.path), *args], input="")


def test_scn_026c_closing_destroys_only_that_environment(repo, terraform):
    """REQ-026 SCN-026c, REQ-002: en una máquina limpia, sin nada generado."""
    mine = environment_label(repo.path, "feature", "feature/a")
    result = destroy(repo, "--env", "feature", "--closed-branch", "feature/a")
    assert result.exit_code == 0, result.output
    assert terraform.ran("destroy") == [mine]
    assert 'provider "aws"' in (terraform_folder(repo.path, "feature", "feature/a") / "main.tf").read_text(encoding="utf-8")


@pytest.mark.parametrize("env, branch", [
    ("prod", "feature/a"), ("hotfix", "hotfix/1.4.1"), ("integration", "release/1.5.0"), ("feature", "main"),
    ("feature", "release/1.5.0")])
def test_scn_002d_closing_a_pull_request_reaches_nothing_else(env, branch, repo, terraform):
    """REQ-002 SCN-002d"""
    result = destroy(repo, "--env", env, "--closed-branch", branch)
    assert result.exit_code != 0 and terraform.calls == []


def test_scn_026d_a_failed_destruction_names_what_is_left(repo, terraform):
    """REQ-026 SCN-026d"""
    terraform.fail_destroy, terraform.created = True, ["aws_rds_cluster.main", "aws_vpc.main"]
    result = destroy(repo, "--env", "feature", "--closed-branch", "feature/a")
    assert result.exit_code == 1
    assert "aws_rds_cluster.main" in result.output and "aws_vpc.main" in result.output


def test_scn_026e_each_open_release_has_its_integration(repo, talk, controls, aws_credentials):
    """REQ-026 SCN-026e"""
    repo("switch", "-q", "release/1.5.0")
    talk("deploy to integration", YES)
    applied = [c for c in controls if c.startswith("terraform apply")]
    assert applied == ["terraform apply:integration-1-5-0"]
    assert environment_label(repo.path, "integration", "release/1.4.0") == "integration-1-4-0"


@pytest.mark.parametrize("profile", WITH_DATABASE)
@pytest.mark.parametrize("env", ["feature", "integration"])
def test_scn_026f_no_customer_data(profile, env):
    """REQ-026 SCN-026f"""
    main_tf = TerraformGenerator().generate(propose(profile), "shop", env)["main.tf"]
    assert not re.search(r"^\s*(restore_to_point_in_time|snapshot_identifier)\b", main_tf, re.MULTILINE)
