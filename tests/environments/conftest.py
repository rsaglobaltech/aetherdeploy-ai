"""A real Git repository with the branches of a project, and a fake cloud."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from safety.conftest import (  # noqa: F401 — fixtures
    aws_credentials,
    controls,
    isolated,
    project,
    talk,
    terraform,
)

_GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


class Repo:
    """v1.4.0 is in prod, on main; release/1.5.0 is open."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self("init", "-q", "-b", "main")
        self.commit("start")
        self("tag", "v1.4.0")
        self("branch", "release/1.5.0")

    def __call__(self, *args: str) -> str:
        done = subprocess.run(["git", *args], cwd=self.path, env={**os.environ, **_GIT_ENV},
                              capture_output=True, text=True, encoding="utf-8")
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    def commit(self, name: str) -> str:
        (self.path / f"{name}.txt").write_text(name, encoding="utf-8")
        self("add", "-A")
        self("commit", "-qm", name)
        return self("rev-parse", "HEAD")

    def branch(self, name: str, start: str) -> None:
        self("switch", "-qc", name, start)

    def merge(self, source: str, into: str) -> None:
        self("switch", "-q", into)
        self("merge", "-q", "--no-ff", "-m", f"merge {source}", source)


@pytest.fixture
def repo(project) -> Repo:  # noqa: F811
    return Repo(project)


@pytest.fixture
def cloud(monkeypatch, controls, terraform, aws_credentials):  # noqa: F811
    """AWS runs what it is asked to; every real build gives a new image. Returns the builds, in order."""
    import json

    import aetherdeploy.agent.graph as graph_mod
    import aetherdeploy.agent.nodes.build as build_mod
    import aetherdeploy.agent.nodes.execution as execution_mod

    builds: list[str] = []
    applied: dict[str, str] = {}

    async def build(*, project_path, env, **_):
        builds.append(f"shop@sha256:{len(builds):064d}")
        build_mod._write_tfvars(project_path, env, {"container_image": builds[-1]})
        return {"ok": True, "image_uri": builds[-1]}

    run = terraform._run

    def remember(command, tf_dir):
        if command == "apply" and (Path(tf_dir) / "terraform.tfvars.json").exists():
            applied[Path(tf_dir).name] = json.loads((Path(tf_dir) / "terraform.tfvars.json").read_text(encoding="utf-8"))["container_image"]
        return run(command, tf_dir)

    terraform._run = remember
    monkeypatch.setattr(graph_mod, "build_node", build_mod.build_node)
    monkeypatch.setattr(build_mod, "is_docker_available", lambda: True)
    monkeypatch.setattr(build_mod, "_build_and_push_aws", build)

    async def login(registry, *_args, **_kwargs):
        return build_mod.BuildResult(ok=True)

    monkeypatch.setattr(build_mod, "docker_login", login)
    monkeypatch.setattr("aetherdeploy.providers.aws.registry.get_ecr_credentials",
                        lambda region: SimpleNamespace(registry="registry", username="AWS", password="x"))
    monkeypatch.setattr(execution_mod.running, "running_version",
                        lambda name, region: next((v for k, v in applied.items() if name.endswith(f"-{k}")), None))
    builds_and_applied = type("Cloud", (), {"builds": builds, "applied": applied, "controls": controls})
    return builds_and_applied


def publish_first(repo: Repo, talk, version: str = "1.4.0") -> None:  # noqa: F811
    """Takes ``version`` to prod through its release, as a person would."""
    yes = {"type": "confirm", "value": True}
    repo.branch(f"release/{version}", "main")
    talk("deploy to release", yes, yes)
    repo.merge(f"release/{version}", "main")
    repo("tag", "-f", f"v{version}")
    talk("deploy to prod", yes, yes)
