"""REQ-022 — Terraform guarda la contraseña fuera de su estado solo desde la 1.11."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import aetherdeploy.cli_doctor as doctor


@pytest.mark.parametrize("version,status", [("1.9.8", "fail"), ("1.11.0", "ok"), ("1.13.0-beta1", "ok"), ("2.0.0", "ok")])
def test_scn_022b_doctor_asks_for_a_terraform_that_can(monkeypatch, version, status):
    """REQ-022 SCN-022b"""
    monkeypatch.setattr(doctor.TerraformRunner, "is_available", lambda self: True)
    monkeypatch.setattr(doctor.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stderr="", stdout=json.dumps({"terraform_version": version}, indent=2)))
    check = doctor._check_terraform()
    assert check.status == status
    assert status == "ok" or "1.11" in check.hint
