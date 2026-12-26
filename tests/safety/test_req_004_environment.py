"""REQ-004 — El entorno es explícito y conocido."""
from __future__ import annotations

import pytest
from typer.testing import CliRunner

from aetherdeploy.cli import app
from aetherdeploy.cli_nlu import detect_action, detect_environments, parse_env_reply
from aetherdeploy.environments import ENVIRONMENTS
from aetherdeploy.sdk import AetherDeploy

from .conftest import deployed, generated, of_type, said


def lists_the_six(text: str) -> bool:
    return all(env in text for env in ("local", "feature", "integration", "release", "hotfix", "prod"))


def test_the_environments_are_six():
    """REQ-004"""
    assert ENVIRONMENTS == ("local", "feature", "integration", "release", "hotfix", "prod")


@pytest.mark.parametrize("flag", [None, ["prod"]])
def test_scn_004a_hotfix_is_recognised(talk, terraform, project, flag):
    """REQ-004 SCN-004a"""
    deployed(project, "hotfix", "prod")
    events = talk("elimina el hotfix", environments=flag)
    waiting = of_type(events, "waiting_destroy")[0]
    assert waiting["environment"] == "hotfix"
    assert "prod" not in waiting["message"]


@pytest.mark.parametrize("phrase, envs", [
    ("despliega en producción", ["prod"]),
    ("despliega en produccion", ["prod"]),
    ("deploy to production", ["prod"]),
    ("deploy to pre-prod", []),
    ("deploy /srv/prod/app", []),
])
def test_scn_004b_production_in_both_languages(phrase, envs):
    """REQ-004 SCN-004b"""
    assert detect_environments(phrase) == envs


def test_scn_004b_the_action_targets_prod(talk, controls):
    """REQ-004 SCN-004b"""
    events = talk("despliega en producción")
    assert of_type(events, "proposal")[0]["data"]["environments"][0]["name"] == "prod"


def test_scn_004c_without_environment_the_conversation_asks(talk, terraform, project):
    """REQ-004 SCN-004c"""
    events = talk("despliega")
    assert lists_the_six(said(events))
    assert of_type(events, "proposal") == []
    assert generated(project) == []


def test_scn_004c_the_answer_continues_the_request(talk, controls):
    """REQ-004 SCN-004c"""
    events = talk("despliega", "hotfix")
    assert of_type(events, "proposal")[0]["data"]["environments"][0]["name"] == "hotfix"


def test_scn_004c_two_environments_are_not_a_choice(talk, terraform):
    """REQ-004 SCN-004c"""
    events = talk("deploy the new feature to prod")
    assert of_type(events, "proposal") == []
    assert lists_the_six(said(events))


def test_scn_004c_cli_asks_and_does_not_assume_prod(terraform, project):
    """REQ-004 SCN-004c"""
    result = CliRunner().invoke(app, ["deploy", "deploy", "-p", str(project), "--dry-run"], input="")
    assert lists_the_six(result.output)
    assert result.exit_code != 0
    assert terraform.calls == []


async def test_scn_004c_sdk_requires_the_environment(terraform, project):
    """REQ-004 SCN-004c"""
    with pytest.raises(ValueError, match="hotfix"):
        await AetherDeploy().deploy(project=str(project), dry_run=True)
    assert terraform.calls == []


@pytest.mark.parametrize("scenario, name", [("SCN-004d", "porduccion"), ("SCN-004e", "staging"), ("SCN-004e", "qa")])
def test_scn_004de_unknown_environments_are_rejected(talk, terraform, project, scenario, name):
    """REQ-004 SCN-004d SCN-004e"""
    for flag in (None, ["prod"]):
        events = talk(f"despliega en {name}", environments=flag)
        assert name in said(events) and lists_the_six(said(events))
        assert of_type(events, "proposal") == []

    result = CliRunner().invoke(app, ["deploy", "x", "-p", str(project), "--env", name, "--dry-run"])
    assert result.exit_code != 0 and lists_the_six(result.output)
    assert parse_env_reply(name) is None
    assert generated(project) == [] and terraform.calls == []


@pytest.mark.parametrize("phrase, envs", [
    ("despliega en release", ["release"]), ("deploy to release", ["release"]), ("plan release", ["release"]),
    ("destroy release", ["release"]), ("elimina la release", ["release"]), ("release", ["release"]),
    ("deploy to the release environment", ["release"]),
    ("deploy to integration", ["integration"]), ("despliega en integración", ["integration"]),
    ("release this to prod", ["prod"]), ("release the app", []), ("run the integration tests", []),
])
def test_scn_004f_release_and_integration(phrase, envs):
    """REQ-004 SCN-004f"""
    assert detect_environments(phrase) == envs


@pytest.mark.parametrize("phrase, action", [
    ("destroy release", "destroy"), ("elimina la release", "destroy"), ("plan release", "plan"),
    ("deploy to release", "deploy"), ("release this to prod", "deploy")])
def test_scn_004f_the_name_is_not_an_action(phrase, action):
    """REQ-004 SCN-004f"""
    assert detect_action(phrase) == action


def test_scn_004f_the_conversation_targets_release(talk, terraform, project):
    """REQ-004 SCN-004f"""
    deployed(project, "release", "prod")
    waiting = of_type(talk("elimina la release"), "waiting_destroy")[0]
    assert waiting["environment"] == "release" and "prod" not in waiting["message"]
