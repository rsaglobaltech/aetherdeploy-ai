"""REQ-014 — Local arranca desde cualquier carpeta."""
from __future__ import annotations

import yaml

from aetherdeploy.agent.nodes.health import EndpointHealth, HealthReport

from .conftest import analysis, make_project, outcome, run_local

FASTAPI = analysis(primary_language="Python", frameworks=["FastAPI"], exposed_ports=[8000], has_dockerfile=False)


def build_of(project) -> dict:
    return yaml.safe_load((project / ".aetherdeploy" / "docker-compose.yml").read_text())["services"]["app"]["build"]


def test_scn_014a_relative_path(machine, tmp_path, monkeypatch):
    """REQ-014 SCN-014a"""
    make_project(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert run_local(".")["deployment_result"].success
    assert build_of(tmp_path) == {"context": str(tmp_path.resolve()), "dockerfile": "Dockerfile"}
    assert all(p.startswith(str(tmp_path.resolve())) for p in machine.docker.running)


def test_scn_014a_dockerfile_in_a_subfolder(machine, tmp_path):
    """REQ-014 SCN-014a"""
    (tmp_path / "docker").mkdir()
    make_project(tmp_path, **{"docker/Dockerfile": "FROM node:20\n"})
    run_local(tmp_path)
    assert build_of(tmp_path)["dockerfile"] == "docker/Dockerfile"


def test_scn_014b_fastapi_installs_dependencies(machine, tmp_path):
    """REQ-014 SCN-014b"""
    (tmp_path / "app").mkdir()
    make_project(tmp_path, **{"requirements.txt": "fastapi\n", "app/main.py": "from fastapi import FastAPI\napp = FastAPI()\n"})
    assert run_local(tmp_path, analysis=FASTAPI)["deployment_result"].success
    dockerfile = (tmp_path / build_of(tmp_path)["dockerfile"]).read_text()
    assert "pip install --no-cache-dir -r requirements.txt" in dockerfile
    app = yaml.safe_load((tmp_path / ".aetherdeploy/docker-compose.yml").read_text())["services"]["app"]
    assert app["command"] == "uvicorn app.main:app --host 0.0.0.0 --port 8000"


def test_scn_014b_the_project_folder_is_not_touched(machine, tmp_path):
    """REQ-014 SCN-014b: nothing is written outside .aetherdeploy."""
    make_project(tmp_path, **{"requirements.txt": "fastapi\n", "main.py": "app = 1\n"})
    before = sorted(p.name for p in tmp_path.iterdir())
    run_local(tmp_path, analysis=FASTAPI)
    assert sorted(p.name for p in tmp_path.iterdir()) == before
    app = yaml.safe_load((tmp_path / ".aetherdeploy/docker-compose.yml").read_text())["services"]["app"]
    assert not any(v.endswith(":/app") for v in app.get("volumes", []))


def test_scn_014c_app_that_does_not_answer(machine, tmp_path):
    """REQ-014 SCN-014c"""
    machine.answers = False
    result = run_local(make_project(tmp_path))
    assert not result["deployment_result"].success
    assert "cannot find module" in outcome(result)["error"]


def test_scn_014c_app_that_exits(machine, tmp_path, monkeypatch):
    """REQ-014 SCN-014c: an exit is reported without waiting for the timeout."""
    import asyncio

    async def slow(*_args, **_kwargs):
        await asyncio.sleep(6)
        return HealthReport([EndpointHealth(url="x", status="fail")])

    monkeypatch.setattr("aetherdeploy.agent.nodes.execution.check_endpoints", slow)
    machine.docker.exited = True
    result = run_local(make_project(tmp_path))
    assert not result["deployment_result"].success
    assert "stopped right after starting" in outcome(result)["error"]
    assert "cannot find module" in outcome(result)["error"]


def test_scn_014c_health_check_cannot_be_skipped(machine, tmp_path, monkeypatch):
    """REQ-014 SCN-014c"""
    monkeypatch.setenv("AETHER_HEALTHCHECK_DISABLED", "1")
    machine.answers = False
    assert not run_local(make_project(tmp_path))["deployment_result"].success
