"""REQ-036 — Una imagen con fallos graves no se despliega."""
from __future__ import annotations

import asyncio
import json
import subprocess
from types import SimpleNamespace

import pytest

import aetherdeploy.agent.nodes.build as build_mod
from aetherdeploy.models import ArchitectureProposal
from aetherdeploy.policy import images


def match(name="CVE-2026-1", severity="Critical", fixed="3.5.4", package="openssl", aliases=()):
    return {"vulnerability": {"id": name, "severity": severity,
                              "fix": {"versions": [fixed] if fixed else [], "state": "fixed" if fixed else "not-fixed"}},
            "relatedVulnerabilities": [{"id": alias} for alias in aliases],
            "artifact": {"name": package, "version": "3.5.1"}}


@pytest.fixture
def real_images(monkeypatch):
    """The real reading of what Grype says, with a chosen answer. Returns how it was called."""
    calls: list[SimpleNamespace] = []

    def answer(*matches, code=0, out=None, err="", installed=True):
        monkeypatch.setattr(images.shutil, "which", lambda name: "/bin/grype" if installed else None)

        def run(cmd, **kwargs):
            assert cmd[0] == "grype"
            calls.append(SimpleNamespace(cmd=cmd, **kwargs))
            if code == "timeout":
                raise subprocess.TimeoutExpired(cmd, 1)
            return subprocess.CompletedProcess(cmd, code, json.dumps({"matches": list(matches)}) if out is None else out, err)
        monkeypatch.setattr(images, "subprocess", SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired))
    answer.calls = calls
    return answer


@pytest.fixture
def registry(monkeypatch, project):
    """Docker and ECR, that do as they are told. Returns what happened, in order."""
    from aetherdeploy.providers.aws import registry as ecr
    done: list[str] = []
    ok = build_mod.BuildResult

    async def build(*, image_uri, tag, **_):
        done.append("build")
        return ok(ok=True, image_uri=f"{image_uri}:{tag}")

    async def push(image, **_):
        done.append("push")
        return ok(ok=True, digest="sha256:" + "a" * 64)

    async def login(*_args, **_kwargs):
        return ok(ok=True)

    monkeypatch.setattr(build_mod, "is_docker_available", lambda: True)
    monkeypatch.setattr(build_mod, "build_image", build)
    monkeypatch.setattr(build_mod, "push_image", push)
    monkeypatch.setattr(build_mod, "docker_login", login)
    monkeypatch.setattr(ecr, "ensure_ecr_repository", lambda name, region: ecr.EcrRepository(name, f"host/{name}", "host", region))
    monkeypatch.setattr(ecr, "get_ecr_credentials", lambda region: ecr.EcrCredentials("host", "AWS", "x"))
    return done


def deploy(project, env="feature", **state) -> dict:
    return asyncio.run(build_mod.build_node({
        "project_path": str(project), "target_environments": [env], "requested_action": "deploy",
        "architecture_proposal": ArchitectureProposal(provider="aws", region="us-east-1", services=[]), **state}))


@pytest.mark.parametrize("severity", ["Critical", "High"])
@pytest.mark.parametrize("env", ["feature", "integration", "release", "hotfix"])
def test_scn_036a_a_serious_one_with_a_fix(real_images, registry, project, env, severity):
    """REQ-036 SCN-036a — Un fallo grave con arreglo"""
    real_images(match(severity=severity))
    result = deploy(project, env)
    assert result["current_step"] == "build_error" and registry == ["build"]
    error = result["errors"][-1]
    assert "CVE-2026-1" in error and "openssl 3.5.1" in error and "3.5.4" in error
    assert real_images.calls[0].cmd[1].startswith("docker:host/")


def test_scn_036a_what_is_not_serious_goes_on(real_images, registry, project):
    """REQ-036 SCN-036a"""
    real_images(match(severity="Medium"), match(severity="Low"), match(severity="Unknown"))
    assert deploy(project)["current_step"] == "build_done" and registry == ["build", "push"]


def test_scn_036b_without_a_fix_it_is_counted(real_images, registry, project):
    """REQ-036 SCN-036b — Un fallo sin arreglo"""
    real_images(match(fixed=""), match("CVE-2026-2", "High", fixed=""), match("CVE-2026-3", "Low", fixed=""))
    result = deploy(project)
    assert result["current_step"] == "build_done" and registry == ["build", "push"]
    assert result["image_builds"]["feature"]["pending_vulnerabilities"] == 2


def test_scn_036c_known_after_validating(real_images, registry, project):
    """REQ-036 SCN-036c — Un fallo conocido después de validar"""
    image = "host/shop/release@sha256:" + "b" * 64
    version = SimpleNamespace(number="1.5.0", built={"image": image})
    real_images(match())
    result = deploy(project, "prod", versions={"prod": version})
    assert result["current_step"] == "build_error" and "CVE-2026-1" in result["errors"][-1]
    assert real_images.calls[0].cmd[1] == f"registry:{image}", "the validated one, by its digest"
    assert not (project / ".aetherdeploy" / "terraform" / "prod" / "terraform.tfvars.json").exists()

    real_images()
    assert deploy(project, "prod", versions={"prod": version})["current_step"] == "build_done"
    assert registry == [], "prod builds nothing"


@pytest.mark.parametrize("problem,told", [
    ({"installed": False}, "Install it"),
    ({"code": 1, "err": "failed to load vulnerability db"}, "failed to load vulnerability db"),
    ({"code": "timeout"}, "did not finish"),
    ({"out": "not json"}, "cannot be read"),
    ({"out": "{}"}, "cannot be read"),
])
@pytest.mark.parametrize("env", ["feature", "prod"])
def test_scn_036d_it_could_not_be_checked(real_images, registry, project, problem, told, env):
    """REQ-036 SCN-036d — Sin poder analizar"""
    real_images(**problem)
    versions = {"prod": SimpleNamespace(number="1.5.0", built={"image": "host/a@sha256:b"})}
    result = deploy(project, env, versions=versions if env == "prod" else {})
    assert result["current_step"] == "build_error" and told in result["errors"][-1]
    assert "push" not in registry


def test_scn_036d_the_project_cannot_hide_anything(real_images, registry, project, monkeypatch):
    """REQ-036 SCN-036d: la configuración de Grype del proyecto o del entorno no se usa."""
    (project / ".grype.yaml").write_text("ignore:\n  - vulnerability: CVE-2026-1\n")
    monkeypatch.setenv("GRYPE_ONLY_FIXED", "true")
    monkeypatch.setenv("GRYPE_DB_CACHE_DIR", "/cache")
    real_images()
    deploy(project)
    call = real_images.calls[0]
    assert str(project) not in str(call.cwd) and "--config" in call.cmd
    assert "GRYPE_ONLY_FIXED" not in call.env and call.env["GRYPE_DB_CACHE_DIR"] == "/cache"
