"""REQ-013 — Local nunca llega a AWS."""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

from .conftest import make_project, outcome, run_local


def compose(project) -> dict:
    return yaml.safe_load((project / ".aetherdeploy" / "docker-compose.yml").read_text())


def test_scn_013a_real_credentials_are_not_inherited(machine, tmp_path, monkeypatch):
    """REQ-013 SCN-013a"""
    real = {"AWS_ACCESS_KEY_ID": "AKIAREALREALREALREAL", "AWS_SECRET_ACCESS_KEY": "real", "AWS_SESSION_TOKEN": "real",
            "AWS_PROFILE": "company", "AWS_ENDPOINT_URL_S3": "https://s3.amazonaws.com",
            "AWS_IGNORE_CONFIGURED_ENDPOINT_URLS": "true", "TF_VAR_aws_region": "eu-west-1",
            "TF_CLI_ARGS_apply": "-target=x"}
    for key, value in real.items():
        monkeypatch.setenv(key, value)
    aws = machine.home / ".aws"
    aws.mkdir()
    (aws / "credentials").write_text("[default]\naws_access_key_id = AKIAREALREALREALREAL\n")

    assert run_local(make_project(tmp_path))["deployment_result"].success
    env = machine.terraform.env
    assert [k for k, v in real.items() if env.get(k) == v] == []
    assert not [k for k in env if k.startswith("TF_VAR") or k.startswith("TF_CLI_ARGS")]
    assert "AKIAREALREALREALREAL" not in " ".join(env.values())
    assert env["AWS_ENDPOINT_URL"].startswith("https://127.0.0.1:")
    assert "EMULATORKEY" in open(env["AWS_SHARED_CREDENTIALS_FILE"]).read()
    for key in ("AWS_SHARED_CREDENTIALS_FILE", "AWS_CONFIG_FILE", "AWS_CA_BUNDLE"):
        assert not env[key].startswith(str(aws))
    assert env["AWS_EC2_METADATA_DISABLED"] == "true"
    assert "PATH" in env


def test_scn_013a_the_app_gets_the_emulator_too(machine, tmp_path):
    """REQ-013 SCN-013a: the application's own AWS calls also stay here."""
    project = make_project(tmp_path)
    run_local(project)
    app = compose(project)["services"]["app"]
    env = dict(e.split("=", 1) for e in app["environment"])
    assert env["AWS_ENDPOINT_URL"].startswith("https://localhost:")
    assert env["AWS_SESSION_TOKEN"] == ""
    assert app["network_mode"] == "service:emulator"
    keys = open(app["env_file"][-1]).read()
    assert "AWS_ACCESS_KEY_ID=EMULATORKEY" in keys


def test_scn_013a_an_app_without_root_can_read_the_certificate(machine, tmp_path):
    """REQ-013 SCN-013a: and it is the only file of the emulator it sees."""
    project = make_project(tmp_path)
    run_local(project)
    source, target, mode = compose(project)["services"]["app"]["volumes"][0].rsplit(":", 2)
    assert (target, mode) == ("/aws-emulator", "ro")
    assert [p.name for p in Path(source).iterdir()] == ["ca.pem"]
    if sys.platform != "win32":
        assert (Path(source) / "ca.pem").stat().st_mode & 0o004


def test_scn_013b_emulator_does_not_respond(machine, tmp_path):
    """REQ-013 SCN-013b"""
    machine.docker.emulator_starts = False
    result = run_local(make_project(tmp_path))
    assert not result["deployment_result"].success
    assert "AWS Emulator" in outcome(result)["error"]
    assert "terraform apply" not in machine.log
    assert machine.log[-1] == "down"


def test_scn_013c_only_this_machine(machine, tmp_path):
    """REQ-013 SCN-013c"""
    project = make_project(tmp_path)
    run_local(project)
    ports = [p for s in compose(project)["services"].values() for p in s.get("ports", [])]
    assert ports and all(p.startswith("127.0.0.1:") for p in ports)
