"""REQ-002 — Destruir exige confirmar el entorno."""
from __future__ import annotations

import pytest
from typer.testing import CliRunner

from aetherdeploy.cli import app
from aetherdeploy.sdk import AetherDeploy

from .conftest import deployed, of_type, said


def test_scn_002a_conversation_without_confirmation_destroys_nothing(talk, terraform, project):
    """REQ-002 SCN-002a"""
    deployed(project, "prod")
    events = talk("destroy prod")
    assert terraform.ran("destroy") == []
    assert of_type(events, "waiting_destroy")[0]["environment"] == "prod"


def test_scn_002a_a_plain_yes_is_not_the_name(talk, terraform, project):
    """REQ-002 SCN-002a"""
    deployed(project, "prod")
    events = talk("destroy prod", "yes")
    assert terraform.ran("destroy") == []
    assert "Nothing was destroyed" in said(events)


def test_scn_002b_the_exact_name_destroys_only_that_environment(talk, terraform, project):
    """REQ-002 SCN-002b"""
    deployed(project, "hotfix", "prod")
    talk("destroy hotfix", "hotfix")
    assert terraform.ran("destroy") == ["hotfix"]


def test_scn_002c_another_name_cancels(talk, terraform, project):
    """REQ-002 SCN-002c"""
    deployed(project, "hotfix", "prod")
    talk("destroy hotfix", "prod")
    assert terraform.ran("destroy") == []


@pytest.mark.parametrize("typed, destroyed", [("prod\n", ["prod"]), ("y\n", []), ("PROD\n", []), ("\n", [])])
def test_scn_002_cli_asks_for_the_name(terraform, project, typed, destroyed):
    """REQ-002 SCN-002a SCN-002b"""
    deployed(project, "prod")
    CliRunner().invoke(app, ["destroy", "-p", str(project), "--env", "prod"], input=typed)
    assert terraform.ran("destroy") == destroyed


def test_scn_002_cli_has_no_flag_that_skips_the_confirmation(terraform, project):
    """REQ-002 SCN-002a"""
    deployed(project, "prod")
    CliRunner().invoke(app, ["destroy", "-p", str(project), "--env", "prod", "--yes"])
    assert terraform.ran("destroy") == []


async def test_scn_002_sdk_needs_the_typed_name(terraform, project):
    """REQ-002 SCN-002a SCN-002b SCN-002c"""
    deployed(project, "prod")
    agent = AetherDeploy()

    async def wrong(environment: str) -> str:
        return "yes"

    async def right(environment: str) -> str:
        return environment

    for confirm in (None, wrong):
        with pytest.raises(RuntimeError):
            await agent.destroy(str(project), environment="prod", confirm=confirm)
    assert terraform.ran("destroy") == []
    await agent.destroy(str(project), environment="prod", confirm=right)
    assert terraform.ran("destroy") == ["prod"]
