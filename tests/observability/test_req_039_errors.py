"""REQ-039 — Una versión que da errores se retira."""
from __future__ import annotations

import re

import pytest

from cloud.conftest import WITH_SERVER, block, generate
from cloud.test_req_024_rollback import NEW, OLD, deploy, shop  # noqa: F401 — fixture


@pytest.mark.parametrize("env", ["prod", "release", "hotfix"])
@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_039a_it_watches_the_errors(profile, env):
    """REQ-039 SCN-039a — Prod vigila los errores al desplegar"""
    main_tf = generate(profile, env)
    service = " ".join(block(main_tf, 'resource "aws_ecs_service" "app"').split())
    assert "alarms { alarm_names = [aws_cloudwatch_metric_alarm.errors.alarm_name] enable = true rollback = true }" in service
    # Without the strategy the provider ignores the minutes and says nothing.
    assert re.search(r'deployment_configuration \{ strategy = "ROLLING" #.*? bake_time_in_minutes = 5 \}', service)
    assert "deployment_circuit_breaker { enable = true rollback = true }" in service, "and the ones that never start"


@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_039a_the_alarm_is_faster_than_the_watch(profile):
    """REQ-039 SCN-039a: si tarda más que la vigilancia, no serviría."""
    alarm = block(generate(profile), 'resource "aws_cloudwatch_metric_alarm" "errors"')
    minutes = int(re.search(r"evaluation_periods\s+= (\d+)", alarm).group(1)) * int(re.search(r"period\s+= (\d+)", alarm).group(1)) / 60
    assert minutes < 5
    assert "HTTPCode_Target_5XX_Count" in alarm and "HTTPCode_ELB_5XX_Count" in alarm


def test_scn_039a_a_working_branch_has_no_alarm_to_watch():
    """REQ-039 SCN-039a"""
    service = block(generate("small", "feature"), 'resource "aws_ecs_service" "app"')
    assert "alarms {" not in service and "bake_time" not in service


@pytest.mark.parametrize("terraform_says", ["failed", "fine"])
def test_scn_039b_the_person_knows_it_was_withdrawn(shop, terraform, monkeypatch, terraform_says):  # noqa: F811
    """REQ-039 SCN-039b — El despliegue retirado termina con error"""
    terraform.fail_apply = terraform_says == "failed"
    result = deploy(shop, monkeypatch, OLD)
    assert not result["success"] and result["running_image"] == OLD
    assert "previous version is still running" in result["error"] and NEW not in result["error"]


def test_scn_039b_the_command_ends_with_an_error(repo, cloud, terraform, monkeypatch):
    """REQ-039 SCN-039b"""
    from typer.testing import CliRunner

    import aetherdeploy.agent.nodes.execution as execution_mod
    from aetherdeploy.cli import app
    monkeypatch.setattr(execution_mod.running, "running_version", lambda name, region: OLD)
    repo.branch("feature/broken", "main")
    result = CliRunner().invoke(app, ["deploy", "x", "--env", "feature", "--non-interactive", "-p", str(repo.path)])
    assert result.exit_code != 0 and "previous version is still running" in result.output.replace("\n", " ")
