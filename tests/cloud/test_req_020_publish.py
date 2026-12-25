"""REQ-020 — Se publica lo construido."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from aetherdeploy.agent.nodes import build as build_mod
from aetherdeploy.agent.nodes import execution as execution_mod
from aetherdeploy.docker.builder import BuildResult, pushed_digest
from aetherdeploy.providers.aws import site as site_mod
from aetherdeploy.providers.aws.registry import EcrCredentials, EcrRepository

from .conftest import WITH_SERVER, block, generate, propose
from safety.conftest import deployed, generated, said

YES = {"type": "confirm", "value": True}
DIGEST = "sha256:" + "a" * 64
REPO = "123456789012.dkr.ecr.us-east-1.amazonaws.com/shop/prod"


def test_scn_020a_the_pushed_digest_reaches_terraform(project):
    """REQ-020 SCN-020a"""
    pushed = AsyncMock(return_value=BuildResult(ok=True, stdout=f"abc: digest: {DIGEST} size: 1570", digest=DIGEST))
    with patch.object(build_mod, "is_docker_available", return_value=True), \
         patch("aetherdeploy.providers.aws.registry.ensure_ecr_repository",
               return_value=EcrRepository("shop/prod", REPO, REPO.split("/")[0], "us-east-1")), \
         patch("aetherdeploy.providers.aws.registry.get_ecr_credentials", return_value=EcrCredentials("r", "AWS", "x")), \
         patch.object(build_mod, "docker_login", new=AsyncMock(return_value=BuildResult(ok=True))), \
         patch.object(build_mod, "build_image", new=AsyncMock(return_value=BuildResult(ok=True, image_uri=f"{REPO}:abc"))), \
         patch.object(build_mod, "push_image", new=pushed):
        result = asyncio.run(build_mod.build_node({
            "project_path": str(project), "requested_action": "deploy", "target_environments": ["prod"],
            "architecture_proposal": propose("micro")}))
    assert result["current_step"] == "build_done"
    variables = json.loads((project / ".aetherdeploy/terraform/prod/terraform.tfvars.json").read_text())
    assert variables["container_image"] == f"{REPO}@{DIGEST}"
    assert [c.args[0] for c in pushed.await_args_list] == [f"{REPO}:abc"], "no latest"


def test_scn_020a_the_digest_is_read_from_docker():
    """REQ-020 SCN-020a"""
    assert pushed_digest(f"The push refers to x\nabc: digest: {DIGEST} size: 1570\n") == DIGEST
    assert pushed_digest("nothing") is None


@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_020a_the_service_only_accepts_a_digest(profile):
    """REQ-020 SCN-020a"""
    main_tf = generate(profile)
    assert ":latest" not in main_tf and "aws_ecr_repository" not in main_tf
    assert "image     = var.container_image" in block(main_tf, 'resource "aws_ecs_task_definition" "app"')
    assert "@sha256:" in block(main_tf, 'variable "container_image"')


@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_020b_the_port_of_the_project(profile):
    """REQ-020 SCN-020b"""
    main_tf = generate(profile, port=3000)
    assert "default = 3000" in block(main_tf, 'variable "container_port"')
    assert "8080" not in main_tf
    for header, line in ((' "aws_lb_target_group" "app"', "= var.container_port"),
                         (' "aws_ecs_task_definition" "app"', "containerPort = var.container_port"),
                         (' "aws_ecs_task_definition" "app"', 'name = "PORT", value = tostring(var.container_port)'),
                         (' "aws_ecs_service" "app"', "container_port   = var.container_port")):
        assert line in block(main_tf, "resource" + header)


def test_scn_020c_the_health_path_of_the_project(tmp_path):
    """REQ-020 SCN-020c"""
    target = lambda **kw: block(generate("standard", **kw), 'resource "aws_lb_target_group" "app"')  # noqa: E731
    silent = target(path=tmp_path)
    assert "actuator" not in silent
    assert 'path                = "/"' in silent
    (tmp_path / "server.js").write_text("app.get('/health', (q, r) => r.send('ok'))")
    known = target(path=tmp_path)
    assert 'path                = "/health"' in known
    # Only a server error is a bad answer: a route found in the code may be mounted under another one.
    assert 'matcher             = "200-499"' in silent and 'matcher             = "200-499"' in known
    (tmp_path / "server.js").write_text("app.get('/healthz', (q, r) => r.send('ok'))")
    assert 'path                = "/healthz"' in target(path=tmp_path)


def test_scn_020c_spring_needs_actuator(tmp_path):
    """REQ-020 SCN-020c"""
    target = lambda: block(generate("standard", framework="Spring Boot", path=tmp_path), 'resource "aws_lb_target_group" "app"')  # noqa: E731
    (tmp_path / "pom.xml").write_text("<project/>")
    assert "actuator" not in target()
    (tmp_path / "pom.xml").write_text("<artifactId>spring-boot-starter-actuator</artifactId>")
    assert 'path                = "/actuator/health"' in target()


class FakeAws:
    """S3 and CloudFront that remember what they were asked."""

    def __init__(self):
        self.files, self.invalidated = {}, []

    def client(self, name, **_):
        return self

    def upload_file(self, path, bucket, key, ExtraArgs=None):
        self.files[(bucket, key)] = ExtraArgs["ContentType"]

    def create_invalidation(self, DistributionId, InvalidationBatch):
        self.invalidated.append((DistributionId, InvalidationBatch["Paths"]["Items"]))


@pytest.fixture
def aws(monkeypatch):
    fake = FakeAws()
    monkeypatch.setattr(site_mod, "_client", lambda name, region: fake)
    return fake


@pytest.fixture
def healthy(monkeypatch):
    async def ok(endpoints, **_):
        return SimpleNamespace(ok=True, any_probed=False, checks=[], summary=lambda: "")
    monkeypatch.setattr(execution_mod, "check_endpoints", ok)


def test_scn_020d_a_static_site_is_uploaded(talk, controls, terraform, aws, aws_credentials, site, healthy):
    """REQ-020 SCN-020d"""
    terraform.outputs = {"site_url": {"value": "https://d1.cloudfront.net"}, "s3_bucket": {"value": "shop-site"},
                         "distribution_id": {"value": "E1"}}
    events = talk("deploy to prod", YES, path=site)
    assert aws.files == {("shop-site", "index.html"): "text/html", ("shop-site", "assets/app.js"): aws.files[("shop-site", "assets/app.js")]}
    assert "javascript" in aws.files[("shop-site", "assets/app.js")]
    assert aws.invalidated == [("E1", ["/*"])]
    assert any("https://d1.cloudfront.net" in str(e.get("endpoints")) for e in events)


def test_scn_020d_a_failed_upload_is_an_error(talk, controls, terraform, aws, aws_credentials, site, healthy, monkeypatch):
    """REQ-020 SCN-020d"""
    terraform.outputs = {"s3_bucket": {"value": "shop-site"}, "distribution_id": {"value": "E1"}}
    monkeypatch.setattr(aws, "upload_file", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("denied")))
    events = talk("deploy to prod", YES, path=site)
    assert "denied" in said(events) and not [e for e in events if e["type"] == "deployment_complete"]


def test_scn_020e_a_site_without_compiling(talk, controls, aws_credentials, site):
    """REQ-020 SCN-020e"""
    (site / "dist" / "index.html").unlink()
    told = said(talk("deploy to prod", YES, path=site))
    assert "npm run build" in told
    assert generated(site) == [] and controls == []


def test_scn_020e_a_site_without_build_step_publishes_only_web_files(tmp_path):
    """REQ-020 SCN-020e"""
    for name in ("index.html", "style.css", "server.pem", "package.json", ".env", "Dockerfile"):
        (tmp_path / name).write_text("x")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "a.js").write_text("x")
    assert sorted(site_mod.files_to_publish(tmp_path)) == ["index.html", "style.css"]


def test_scn_020f_a_server_needs_a_dockerfile(talk, controls, aws_credentials, project):
    """REQ-020 SCN-020f"""
    (project / "Dockerfile").unlink()
    told = said(talk("deploy to prod", YES))
    assert "Dockerfile" in told
    assert generated(project) == [] and controls == []


def test_scn_020f_a_plan_needs_no_image(terraform, project):
    """REQ-020 SCN-020f — a plan shows the infrastructure before any image exists."""
    folder = deployed(project, "prod") / ".aetherdeploy/terraform/prod"
    (folder / "main.tf").write_text(generate("micro"), encoding="utf-8")
    asyncio.run(execution_mod._terraform_plan_env(project, propose("micro"), "prod"))
    assert "@sha256:" in terraform.variables["plan"]["container_image"]
    (folder / "terraform.tfvars.json").write_text(json.dumps({"container_image": f"{REPO}@{DIGEST}"}))
    asyncio.run(execution_mod._terraform_plan_env(project, propose("micro"), "prod"))
    assert not terraform.variables["plan"]
