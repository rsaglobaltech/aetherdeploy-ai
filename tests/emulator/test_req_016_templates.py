"""REQ-016 — Las plantillas AWS se aplican en el emulador."""
from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest
import yaml

from aetherdeploy import emulator as emulator_pkg
from aetherdeploy.docker.runner import DockerRunner
from aetherdeploy.emulator import runner
from aetherdeploy.models import ArchitectureProposal, ProposalMetadata, ServiceRecommendation
from aetherdeploy.terraform.generator import TerraformGenerator
from aetherdeploy.terraform.runner import TerraformRunner

PROFILES = ["nano", "micro", "small", "standard", "large"]
SERVICES = [
    ServiceRecommendation("ECS", "compute", "", "", "aws_ecs_cluster"),
    ServiceRecommendation("VPC", "networking", "", "", "aws_vpc"),
    ServiceRecommendation("Aurora", "database", "", "", "aws_rds_cluster"),
    ServiceRecommendation("Redis", "cache", "", "", "aws_elasticache_cluster"),
]


class TemplateError(AssertionError):
    pass


def render(profile: str) -> str:
    metadata = ProposalMetadata(profile=profile, confidence=1, deploy_time_estimate="", cost_low_usd=0, cost_high_usd=0)
    proposal = ArchitectureProposal(provider="aws", region="us-east-1", services=SERVICES, metadata=metadata)
    return TerraformGenerator().generate(proposal, f"check-{profile}", "local")["main.tf"]


def version() -> str:
    out = subprocess.run(["docker", "run", "--rm", runner.IMAGE, "--version"], capture_output=True, text=True).stdout
    return " ".join(out.split())


def check(profile: str, main_tf: str, folder: Path, emulator) -> None:
    """Applies a template and plans it again; an error names the template and the emulator."""
    (folder / "main.tf").write_text(main_tf, encoding="utf-8")
    terraform = TerraformRunner(env=emulator.terraform_environment("us-east-1"))
    for step in (terraform.init, lambda d: terraform.apply(d, auto_approve=True), terraform.plan):
        result = step(folder)
        if not result.ok:
            raise TemplateError(f"Template {profile} failed in AWS Emulator [{version()}]:\n{result.stderr[-3000:]}")
    if "No changes." not in result.stdout:
        raise TemplateError(f"Template {profile} changes on a second plan [{version()}]:\n{result.stdout[-3000:]}")


@pytest.fixture
def emulator(tmp_path_factory):
    folder = tmp_path_factory.mktemp("emulator")
    instance = emulator_pkg.for_project(folder, app_port=0)
    instance.prepare()
    service = {**instance.service(0), "ports": [f"127.0.0.1:{instance.port}:{instance.port}"]}
    compose = folder / "docker-compose.yml"
    compose.write_text(yaml.dump({
        "name": emulator_pkg.project_id(folder), "services": {runner.SERVICE: service}, "networks": {"app-net": {}}}))
    docker = DockerRunner()
    try:
        started = docker.up(compose)
        assert started.ok, started.stderr
        asyncio.run(runner.wait_until_ready(instance))
        print("AWS Emulator:", version())
        yield instance
    finally:
        docker.down(compose)
        runner.forget(folder)


@pytest.mark.parametrize("profile", PROFILES)
def test_scn_016a_016b_template(profile, emulator, tmp_path):
    """REQ-016 SCN-016a SCN-016b"""
    check(profile, render(profile), tmp_path, emulator)


def test_scn_016c_a_broken_template_is_named(emulator, tmp_path):
    """REQ-016 SCN-016c"""
    broken = render("small").replace('"15"', '"15.4"')
    assert '"15.4"' in broken
    with pytest.raises(TemplateError, match=r"Template small failed in AWS Emulator \[Version: \d"):
        check("small", broken, tmp_path, emulator)
