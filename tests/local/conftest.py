"""A fake Docker and a fake Terraform that remember what local asked of them."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import aetherdeploy.agent.nodes.execution as execution_mod
from aetherdeploy.agent.nodes.health import EndpointHealth, HealthReport
from aetherdeploy.emulator import runner as emulator_mod
from aetherdeploy.models import ArchitectureProposal, ProjectAnalysis

KEYS = "[default]\naws_access_key_id = EMULATORKEY\naws_secret_access_key = emulator-secret\n"


class FakeDocker:
    """Starting the emulator writes its files, as the real container does."""

    def __init__(self, log: list[str]) -> None:
        self.log = log
        self.available = True
        self.emulator_starts = True
        self.exited = False
        self.running: dict[str, Path] = {}

    def is_available(self) -> bool:
        return self.available

    def up(self, compose_file: Path, services=()) -> SimpleNamespace:
        self.log.append(f"up {' '.join(services)}")
        self.running[str(compose_file)] = compose_file
        return SimpleNamespace(ok=True, stdout="", stderr="")

    def down(self, compose_file: Path, volumes: bool = False) -> SimpleNamespace:
        self.log.append("down")
        self.running.pop(str(compose_file), None)
        return SimpleNamespace(ok=True, stdout="", stderr="")

    def logs(self, compose_file: Path, service=None, tail: int = 50) -> SimpleNamespace:
        return SimpleNamespace(ok=True, stdout="app | Error: cannot find module", stderr="")

    def has_exited(self, compose_file: Path, service: str) -> bool:
        return self.exited

    def publishes(self, compose_file: Path, service: str, port: int) -> bool:
        return str(compose_file) in self.running


class FakeTerraform:
    def __init__(self, log: list[str]) -> None:
        self.log = log
        self.available = True
        self.error = ""
        self.env: dict[str, str] | None = None

    def is_available(self) -> bool:
        return self.available

    def with_env(self, env: dict[str, str]) -> "FakeTerraform":
        self.env = env
        return self

    async def init_streaming(self, workdir, **_kwargs):
        self.log.append("terraform init")
        return SimpleNamespace(ok=True, stdout="", stderr="")

    async def apply_streaming(self, workdir, **_kwargs):
        self.log.append("terraform apply")
        return SimpleNamespace(ok=not self.error, stdout="", stderr=self.error)

    def resources(self, workdir) -> list[str]:
        return ["aws_ecs_cluster.main", "aws_vpc.main"]


@pytest.fixture
def machine(monkeypatch, tmp_path_factory):
    """This computer, with Docker and Terraform installed and nothing listening."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    log: list[str] = []
    docker, terraform = FakeDocker(log), FakeTerraform(log)
    this = SimpleNamespace(log=log, docker=docker, terraform=terraform, busy=set(), answers=True, home=home)

    async def ready(emulator, timeout=0):
        if not docker.emulator_starts:
            raise emulator_mod.EmulatorError("AWS Emulator did not respond")
        emulator.files.mkdir(parents=True, exist_ok=True)
        emulator.credentials.write_text(KEYS)
        emulator.certificate.write_text("certificate")
        emulator.certificate.chmod(0o600)  # as the real one

    async def probe(endpoints, *_args, **_kwargs):
        log.append("probe")
        status = "ok" if this.answers else "fail"
        if not this.answers:
            await asyncio.sleep(0)
        return HealthReport([EndpointHealth(url=u, status=status) for u in endpoints])

    monkeypatch.setattr(execution_mod, "_docker", docker)
    monkeypatch.setattr(execution_mod, "_terraform", terraform)
    monkeypatch.setattr(emulator_mod, "wait_until_ready", ready)
    monkeypatch.setattr(emulator_mod, "port_is_busy", lambda port: port in this.busy)
    monkeypatch.setattr(execution_mod, "check_endpoints", probe)
    return this


def analysis(**changes) -> ProjectAnalysis:
    values = dict(primary_language="Node.js", frameworks=["Express"], architecture="monolith",
                  infrastructure_hints=[], dependencies=[], exposed_ports=[3000], has_dockerfile=True)
    return ProjectAnalysis(**{**values, **changes})


def make_project(folder: Path, **files: str) -> Path:
    """A project on disk with its local Terraform already generated."""
    tf = folder / ".aetherdeploy" / "terraform" / "local"
    tf.mkdir(parents=True)
    (tf / "main.tf").write_text("terraform {}\n")
    for name, text in (files or {"Dockerfile": "FROM node:20-alpine\n"}).items():
        (folder / name.replace("__", ".")).write_text(text)
    return folder


def run_local(path: Path, action: str = "deploy", **state) -> dict:
    """Runs the real execution node on the local environment."""
    return asyncio.run(execution_mod.execution_node({
        "project_path": str(path), "target_environments": ["local"], "requested_action": action,
        "project_analysis": state.pop("analysis", analysis()),
        "architecture_proposal": ArchitectureProposal(provider="aws", region="us-east-1"),
        "messages": [], "errors": [], **state,
    }))


def outcome(result: dict) -> dict:
    return result["deployment_result"].environments["local"]


def dump(result: dict) -> str:
    return json.dumps(result["deployment_result"].environments, default=str)
