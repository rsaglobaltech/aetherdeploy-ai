"""Projects, proposals and generated Terraform for the real environments."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from aetherdeploy.agent.nodes.generation import runtime_of
from aetherdeploy.models import (
    ApplicationTopology,
    ArchitectureProposal,
    ProjectAnalysis,
    ServiceSummary,
)
from aetherdeploy.providers.aws.provider import AWSProvider
from aetherdeploy.terraform.generator import TerraformGenerator

from safety.conftest import (  # noqa: F401 — fixtures
    any_branch, aws_credentials, controls, isolated, project, talk, terraform,
)

PROFILES = ["nano", "micro", "small", "standard", "large", "enterprise"]
WITH_SERVER = PROFILES[1:]
WITH_DATABASE = PROFILES[2:]
EVERYTHING = ["has-database", "has-cache", "has-queue", "has-payment"]


def propose(profile: str, hints: list[str] | None = None, port: int = 3000) -> ArchitectureProposal:
    hints = EVERYTHING if hints is None else hints
    service = ServiceSummary(name="shop", path_relative=".", language="Node.js", framework="Express",
                             hints=hints, ports=[port], has_dockerfile=True)
    topology = ApplicationTopology(project_name="shop", profile=profile, service_count=1, services=[service],
                                   all_hints=hints, has_compose=False, compose_service_count=0)
    return AWSProvider().recommend_architecture(topology.as_project_analysis(), ["prod"], topology=topology)


def generate(profile: str, env: str = "prod", hints: list[str] | None = None, port: int = 3000,
             framework: str = "Express", path: Path | None = None) -> str:
    analysis = ProjectAnalysis(primary_language="Node.js", frameworks=[framework], exposed_ports=[port])
    return TerraformGenerator().generate(
        propose(profile, hints, port), "shop", env, app=runtime_of(analysis, path or Path("/nonexistent")))["main.tf"]


def block(main_tf: str, header: str) -> str:
    """The Terraform block that starts with ``header``, up to its closing brace."""
    start = main_tf.index(header)
    return main_tf[start:main_tf.index("\n}", start) + 2]


def resources(main_tf: str) -> set[str]:
    return set(re.findall(r'^resource "(\w+)"', main_tf, re.MULTILINE))


@pytest.fixture
def site(tmp_path) -> Path:
    """A static site that is already compiled."""
    folder = tmp_path / "site"
    (folder / "dist" / "assets").mkdir(parents=True)
    (folder / "package.json").write_text('{"name": "site", "scripts": {"build": "vite build"}, "devDependencies": {"vite": "5"}}')
    (folder / "index.html").write_text("<script src=/src/main.js></script>")
    (folder / "dist" / "index.html").write_text("<h1>built</h1>")
    (folder / "dist" / "assets" / "app.js").write_text("1")
    (folder / "dist" / ".env").write_text("SECRET=1")
    return folder
