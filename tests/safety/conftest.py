"""Shared harness: a fake Terraform and no network, LLM or cloud account."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import aetherdeploy.agent.nodes.execution as execution_mod
import aetherdeploy.agent.nodes.policy as policy_mod
import aetherdeploy.config as config_mod
from aetherdeploy.policy.checker import PolicyReport, PolicyResult


class FakeTerraform:
    """Records every Terraform call as (command, environment)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.fail_apply = False
        self.fail_destroy = False
        self.outputs: dict = {}
        self.created: list[str] = []
        self.variables: dict[str, dict | None] = {}
        self.targets: list[str] = []
        self.planned = 0
        self.applied_plans: list[str] = []

    def is_available(self) -> bool:
        return True

    def resources(self, tf_dir) -> list[str]:
        return self.created

    def _run(self, command: str, tf_dir) -> SimpleNamespace:
        self.calls.append((command, Path(tf_dir).name))
        ok = not (command == "apply" and self.fail_apply or command == "destroy" and self.fail_destroy)
        return SimpleNamespace(ok=ok, stdout=json.dumps(self.outputs), stderr="" if ok else f"Error: {command} failed", returncode=0 if ok else 1)

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)

        command = name.removesuffix("_streaming")

        def call(tf_dir, *args, **kwargs):
            return self._run(command, tf_dir)

        async def stream(tf_dir, *args, **kwargs):
            self.variables[command] = kwargs.get("vars")
            self.targets += kwargs.get("targets") or []
            if kwargs.get("out"):
                self.planned += 1
                (Path(tf_dir) / kwargs["out"]).write_text(f"plan {self.planned}", encoding="utf-8")
            if kwargs.get("plan"):
                self.applied_plans.append((Path(tf_dir) / kwargs["plan"]).read_text(encoding="utf-8"))
            return self._run(command, tf_dir)

        return stream if name.endswith("_streaming") else call

    def ran(self, command: str) -> list[str]:
        return [env for cmd, env in self.calls if cmd == command]


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path_factory):
    """No real home, credentials, LLM, state bucket or image build."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # what Path.home() reads on Windows
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_PROFILE", "LOCALSTACK_AUTH_TOKEN",
                "AETHER_POLICY_DISABLED", "AETHER_ALLOW_POLICY", "AETHER_PERSIST_PATH"):
        monkeypatch.delenv(key, raising=False)
    from aetherdeploy.agent.graph import _ENV_PERSIST_PATH
    monkeypatch.setenv(_ENV_PERSIST_PATH, "")
    monkeypatch.setenv("AETHER_LLM_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("AETHER_LLM_BACKEND", "ollama")
    monkeypatch.setenv("AETHER_LLM_WAIT_FOREVER", "false")
    monkeypatch.setenv("AETHER_STATE_BACKEND", "local")
    monkeypatch.setenv("AETHER_ALERT_EMAIL", "team@example.com")  # prod needs it: REQ-038
    monkeypatch.setenv("AETHER_LOG_FILE", str(home / "agent.jsonl"))
    monkeypatch.setattr("aetherdeploy.cli._hydrate_environment", lambda: None)
    monkeypatch.setattr(config_mod, "_config", None)
    yield
    config_mod._config = None


@pytest.fixture(autouse=True)
def any_branch(monkeypatch):
    """These projects have no Git: tests/environments covers which branch and version goes where."""
    monkeypatch.setattr("aetherdeploy.agent.nodes.guards.why_not_from_here", lambda path, env: None)
    monkeypatch.setattr("aetherdeploy.agent.nodes.guards.why_not_this_version", lambda path, env, releases: (None, None))


@pytest.fixture
def aws_credentials(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")

    async def valid(*_args, **_kwargs):
        return True, "credentials valid"

    monkeypatch.setattr("aetherdeploy.conversation.validate_provider_credentials", valid)
    monkeypatch.setattr("aetherdeploy.conversation.validate_required_credentials", valid)


@pytest.fixture
def terraform(monkeypatch) -> FakeTerraform:
    fake = FakeTerraform()
    monkeypatch.setattr(execution_mod, "_terraform", fake)
    return fake


@pytest.fixture
def controls(monkeypatch, terraform):
    """Every control passes and records its name, in order, next to Terraform's calls."""
    order: list[str] = []

    def gate(tf_dir, allowlist=None, **_kwargs):
        order.append(f"policy:{Path(tf_dir).name}")
        return PolicyResult(blocked=False, report=PolicyReport(tools_run=["checkov"]))

    def recording(name):
        async def node(state):
            order.append(name)
            return {"current_step": f"{name}_done"}
        return node

    monkeypatch.setattr(policy_mod, "run_policy_gate", gate)
    import aetherdeploy.agent.graph as graph_mod
    for name in ("secrets", "cost", "preflight", "build"):
        monkeypatch.setattr(graph_mod, f"{name}_node", recording(name))
    original = terraform._run

    def run(command, tf_dir):
        order.append(f"terraform {command}:{Path(tf_dir).name}")
        return original(command, tf_dir)

    terraform._run = run
    return order


@pytest.fixture
def project(sample_node_project: Path) -> Path:
    return sample_node_project


def deployed(project: Path, *envs: str) -> Path:
    """A project whose environments already have generated Terraform."""
    for env in envs:
        folder = project / ".aetherdeploy" / "terraform" / env
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "main.tf").write_text("terraform {}\n")
    return project


@pytest.fixture
def talk(monkeypatch, capsys, project):
    """Runs the conversation with scripted commands and returns its events."""
    def run(*commands, path: Path | None = None, environments=None) -> list[dict]:
        from aetherdeploy.cli import _stream_mode

        lines = []
        for command in commands:
            if isinstance(command, str):
                command = {"type": "message", "content": command,
                           "project_path": str(path or project), "environments": environments}
            lines.append(json.dumps(command) + "\n")
        monkeypatch.setattr("sys.stdin", iter(lines))
        capsys.readouterr()
        asyncio.run(_stream_mode())
        return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    return run


def said(events: list[dict]) -> str:
    return "\n".join(str(e.get("content") or e.get("message") or "") for e in events)


def of_type(events: list[dict], kind: str) -> list[dict]:
    return [e for e in events if e["type"] == kind]


def generated(project: Path) -> list[str]:
    base = project / ".aetherdeploy" / "terraform"
    return sorted(p.name for p in base.iterdir()) if base.exists() else []
