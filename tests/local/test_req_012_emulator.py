"""REQ-012 — Local usa AWS Emulator."""
from __future__ import annotations

import io
import subprocess
from pathlib import Path

import pytest
from rich.console import Console

from aetherdeploy.cli_credentials import check_credentials_for_envs, credential_fields_for
from aetherdeploy.docker.runner import DockerResult, DockerRunner
from aetherdeploy.models import ArchitectureProposal
from aetherdeploy.output import renderer as renderer_mod
from aetherdeploy.terraform.generator import TerraformGenerator

from .conftest import make_project, outcome, run_local

ROOT = Path(__file__).parents[2]


def test_scn_012a_infrastructure_then_app(machine, tmp_path):
    """REQ-012 SCN-012a"""
    result = run_local(make_project(tmp_path))
    assert result["deployment_result"].success, result["errors"]
    assert result["deployment_result"].endpoints == ["http://localhost:3000"]
    steps = [s for s in machine.log if s != "down"]
    assert steps == ["up emulator", "terraform init", "terraform apply", "up app", "probe"]


def test_scn_012a_starting_the_app_keeps_the_emulator(monkeypatch, tmp_path):
    """REQ-012 SCN-012a: Compose 5.1 replaces a running container whose image is
    built again, and the emulator would lose the infrastructure just created."""
    docker, commands = DockerRunner(), []
    monkeypatch.setattr(docker, "_run", lambda args, _file: commands.append(args) or DockerResult(0, "", ""))
    docker.up(tmp_path / "docker-compose.yml", ("app",))
    assert commands == [["build", "app"], ["up", "-d", "--no-recreate", "app"]]


def test_scn_012a_no_credentials_asked(monkeypatch):
    """REQ-012 SCN-012a"""
    monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
    assert check_credentials_for_envs(["local"], "aws") is None
    assert credential_fields_for(["local"], "aws")["fields"] == []


def test_scn_012a_generation_writes_local_terraform(tmp_path):
    """REQ-012 SCN-012a"""
    import asyncio

    from aetherdeploy.agent.nodes.generation import generation_node

    asyncio.run(generation_node({"project_path": str(tmp_path), "target_environments": ["local"],
                                 "architecture_proposal": ArchitectureProposal(provider="aws", region="us-east-1")}))
    text = (tmp_path / ".aetherdeploy/terraform/local/main.tf").read_text()
    assert 'backend "s3"' not in text


def test_no_localstack_left():
    """REQ-012: the product does not name LocalStack anywhere."""
    tracked = subprocess.run(["git", "ls-files", "src", "cli-ui/src", "README.md", "*.yml", "tests/fixtures"],
                             cwd=ROOT, capture_output=True, text=True).stdout.split()
    if not tracked:
        pytest.skip("not a git checkout")
    # The analyzer still recognises it in the compose file of an analysed project.
    tracked.remove("src/aetherdeploy/analyzers/detector.py")
    found = [f for f in tracked if (ROOT / f).is_file()
             and any(w in (ROOT / f).read_text(errors="ignore").lower() for w in ("localstack", ":4566"))]
    assert found == []


def test_scn_012b_result_separates_emulated(machine, tmp_path, monkeypatch):
    """REQ-012 SCN-012b"""
    result = run_local(make_project(tmp_path))["deployment_result"]
    assert result.environments["local"]["emulated"] == ["aws_ecs_cluster.main", "aws_vpc.main"]
    assert not any("aws_" in e for e in result.endpoints)

    out = io.StringIO()
    monkeypatch.setattr(renderer_mod, "console", Console(file=out, width=120))
    renderer_mod.Renderer().render_deployment_result(result)
    text = out.getvalue()
    assert "http://localhost:3000" in text
    assert "AWS Emulator" in text and "aws_vpc.main" in text


@pytest.mark.parametrize("missing", ["terraform", "docker"])
def test_scn_012c_missing_program(machine, tmp_path, missing):
    """REQ-012 SCN-012c"""
    getattr(machine, missing).available = False
    result = run_local(make_project(tmp_path))
    assert not result["deployment_result"].success
    assert missing in outcome(result)["error"].lower()
    assert machine.log == []


def test_scn_012d_infrastructure_fails(machine, tmp_path):
    """REQ-012 SCN-012d"""
    machine.terraform.error = "Error: InvalidParameterCombination: Cannot find version 15.4"
    result = run_local(make_project(tmp_path))
    assert not result["deployment_result"].success
    assert "Cannot find version 15.4" in outcome(result)["error"]
    assert "up app" not in machine.log
    assert machine.log[-1] == "down"


def test_templates_have_no_endpoints():
    """REQ-012: the emulator is chosen by the environment, not written in the templates."""
    text = TerraformGenerator().generate(ArchitectureProposal(provider="aws", region="us-east-1"), "x", "local")
    assert "endpoints {" not in text["main.tf"]
