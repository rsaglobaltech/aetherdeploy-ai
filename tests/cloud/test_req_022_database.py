"""REQ-022 — La base de datos queda conectada y protegida."""
from __future__ import annotations

import asyncio
import re

import pytest

import aetherdeploy.agent.nodes.execution as execution_mod
from aetherdeploy.terraform.runner import TerraformRunner

from .conftest import WITH_DATABASE, block, generate
from safety.conftest import deployed


@pytest.mark.parametrize("profile", WITH_DATABASE)
def test_scn_022a_the_application_gets_its_connection(profile):
    """REQ-022 SCN-022a"""
    task = block(generate(profile), 'resource "aws_ecs_task_definition" "app"')
    plain, secret = task.split("secrets = [")
    for name in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER"):
        assert f'name = "{name}"' in plain
    assert "PASSWORD" not in plain and "DATABASE_URL" not in plain
    for name in ("DB_PASSWORD", "DATABASE_URL"):
        assert re.search(rf'name = "{name}", valueFrom = aws_secretsmanager_secret\.', secret)


def test_scn_022a_without_database_there_is_no_connection():
    """REQ-022 SCN-022a"""
    assert "DB_HOST" not in generate("standard", hints=["has-cache"])


@pytest.mark.parametrize("profile", WITH_DATABASE)
def test_scn_022b_the_password_is_never_stored_by_terraform(profile):
    """REQ-022 SCN-022b — applied for real in tests/emulator."""
    main_tf = generate(profile)
    assert not re.search(r'^resource "random_password"', main_tf, re.MULTILINE)
    assert not re.search(r"\b(master_password|secret_string)\s*=", main_tf)
    assert "master_password_wo " in main_tf and 'required_version = ">= 1.11"' in main_tf
    assert re.search(r"storage_encrypted\s+= true", main_tf)


@pytest.mark.parametrize("profile", WITH_DATABASE)
def test_scn_022c_prod_keeps_a_final_copy(profile):
    """REQ-022 SCN-022c"""
    database = block(generate(profile), 'resource "aws_rds_cluster" "main"')
    assert re.search(r'skip_final_snapshot\s+= var\.environment != "prod"', database)
    assert re.search(r"final_snapshot_identifier\s+= \S+random_id", database)


def destroy(project, confirmations):
    return asyncio.run(execution_mod.execution_node({
        "project_path": str(project), "target_environments": ["prod"], "requested_action": "destroy",
        "destroy_confirmations": confirmations}))["deployment_result"]


@pytest.fixture
def prod(project, terraform):
    folder = deployed(project, "prod") / ".aetherdeploy" / "terraform" / "prod"
    (folder / "main.tf").write_text(generate("small"), encoding="utf-8")
    terraform.created = ["aws_vpc.main", "aws_rds_cluster.main", "aws_lb.main"]
    return project


def test_scn_022d_the_protection_is_removed_after_confirming(prod, terraform):
    """REQ-022 SCN-022d"""
    assert destroy(prod, {"prod": "prod"}).success
    assert [c for c, _ in terraform.calls if c in ("apply", "destroy")] == ["apply", "destroy"]
    assert terraform.variables["apply"] == {"deletion_protection": "false"}
    assert terraform.targets == ["aws_rds_cluster.main", "aws_lb.main"]


def test_scn_022d_what_no_longer_exists_is_not_created_again(prod, terraform):
    """REQ-022 SCN-022d"""
    terraform.created = ["aws_vpc.main"]
    assert destroy(prod, {"prod": "prod"}).success
    assert terraform.ran("apply") == [] and terraform.ran("destroy") == ["prod"]


def test_scn_022d_a_protection_that_stays_stops_the_destruction(prod, terraform):
    """REQ-022 SCN-022d"""
    terraform.fail_apply = True
    assert not destroy(prod, {"prod": "prod"}).success
    assert terraform.ran("destroy") == []


@pytest.mark.parametrize("typed", [{}, {"prod": "yes"}])
def test_scn_022e_without_confirming_nothing_changes(prod, terraform, typed):
    """REQ-022 SCN-022e"""
    assert not destroy(prod, typed).success
    assert terraform.calls == []


@pytest.mark.parametrize("profile", WITH_DATABASE)
def test_scn_022e_only_prod_is_protected(profile):
    """REQ-022 SCN-022e"""
    main_tf = generate(profile)
    assert 'default = true' in block(main_tf, 'variable "deletion_protection"')
    assert 'default = false' in block(generate(profile, "feature"), 'variable "deletion_protection"')
    for header in ('resource "aws_rds_cluster" "main"', 'resource "aws_lb" "main"'):
        assert "= var.deletion_protection" in block(main_tf, header)


def test_scn_022d_terraform_only_touches_what_is_protected(monkeypatch, tmp_path):
    """REQ-022 SCN-022d"""
    ran = []

    async def capture(self, args, workdir, on_line=None):
        ran.append(args)
    monkeypatch.setattr(TerraformRunner, "_run_streaming_async", capture)
    asyncio.run(TerraformRunner().apply_streaming(
        tmp_path, vars={"deletion_protection": "false"}, auto_approve=True, targets=["aws_lb.main"]))
    assert {"-target=aws_lb.main", "-var=deletion_protection=false"} <= set(ran[0])
