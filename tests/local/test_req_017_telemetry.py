"""REQ-017 — El emulador no envía telemetría."""
from __future__ import annotations

import pytest
import yaml

from .conftest import make_project, run_local


def command(project) -> list[str]:
    text = (project / ".aetherdeploy" / "docker-compose.yml").read_text()
    return yaml.safe_load(text)["services"]["emulator"]["command"]


@pytest.mark.parametrize("value", [None, "", "yes", "off"])
def test_scn_017a_off_by_default(machine, tmp_path, monkeypatch, value):
    """REQ-017 SCN-017a"""
    monkeypatch.delenv("AETHER_EMULATOR_TELEMETRY", raising=False)
    if value is not None:
        monkeypatch.setenv("AETHER_EMULATOR_TELEMETRY", value)
    project = make_project(tmp_path)
    run_local(project)
    assert command(project)[-2:] == ["--telemetry", "off"]


def test_scn_017a_only_on_request(machine, tmp_path, monkeypatch):
    """REQ-017 SCN-017a"""
    monkeypatch.setenv("AETHER_EMULATOR_TELEMETRY", "on")
    project = make_project(tmp_path)
    run_local(project)
    assert command(project)[-2:] == ["--telemetry", "on"]
