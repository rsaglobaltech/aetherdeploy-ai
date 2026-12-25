"""REQ-003 — Una frase negada o dudosa no actúa."""
from __future__ import annotations

import pytest

from aetherdeploy.cli_nlu import detect_action

from .conftest import deployed, generated, of_type


@pytest.mark.parametrize("scenario, phrase", [
    ("SCN-003a", "don't destroy prod"),
    ("SCN-003a", "do not deploy to prod"),
    ("SCN-003a", "never destroy hotfix"),
    ("SCN-003b", "no despliegues en prod"),
    ("SCN-003b", "no quiero que elimines prod"),
    ("SCN-003b", "nunca borres hotfix"),
    ("SCN-003c", "hola"),
    ("SCN-003c", "how do I destroy prod?"),
    ("SCN-003c", "¿qué pasa si elimino prod?"),
    ("SCN-003c", "destroy hotfix and deploy prod"),
])
def test_scn_003_no_action(talk, terraform, project, scenario, phrase):
    """REQ-003 SCN-003a SCN-003b SCN-003c"""
    deployed(project, "prod", "hotfix")
    before = generated(project)
    assert detect_action(phrase) is None
    events = talk(phrase)
    assert terraform.calls == []
    assert not [e for t in ("proposal", "waiting_confirmation", "waiting_destroy") for e in of_type(events, t)]
    assert generated(project) == before


@pytest.mark.parametrize("phrase, action", [
    ("deploy to prod", "deploy"),
    ("despliega en producción", "deploy"),
    ("can you deploy to prod?", "deploy"),
    ("elimina el hotfix", "destroy"),
    ("eliminar hotfix", "destroy"),
    ("planifica producción", "plan"),
    ("plan prod without applying", "plan"),
    ("analiza el proyecto", "init"),
])
def test_scn_003_clear_requests_still_work(phrase, action):
    """REQ-003 SCN-003c"""
    assert detect_action(phrase) == action
