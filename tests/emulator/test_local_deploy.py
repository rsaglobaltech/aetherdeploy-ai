"""REQ-012 to REQ-015 with real Docker, Terraform and AWS Emulator."""
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import httpx
import pytest
import yaml

import aetherdeploy.agent.nodes.execution as execution_mod
from aetherdeploy.agent.nodes.generation import generation_node
from aetherdeploy.analyzers.detector import ProjectDetector
from aetherdeploy.models import ArchitectureProposal, ProposalMetadata

# Answers its own question: which AWS does the application see?
NODE_APP = """
const { S3Client, ListBucketsCommand } = require('@aws-sdk/client-s3');
require('http').createServer(async (req, res) => {
  if (req.url !== '/aws') return res.end('hello');
  try { const r = await new S3Client({}).send(new ListBucketsCommand({}));
        res.end(JSON.stringify({ endpoint: process.env.AWS_ENDPOINT_URL, buckets: r.Buckets.map(b => b.Name) })); }
  catch (e) { res.statusCode = 500; res.end(String(e)); }
}).listen(process.env.PORT || 3000);
"""


def node_project(folder: Path, port: int, dockerfile: bool = True, start: str = "node index.js") -> Path:
    folder.mkdir(parents=True)
    (folder / "package.json").write_text(json.dumps({
        "name": folder.name, "version": "1.0.0", "scripts": {"start": start},
        "dependencies": {"@aws-sdk/client-s3": "^3.0.0", "express": "^4.18.0"}}))
    (folder / "index.js").write_text(NODE_APP)
    if dockerfile:
        (folder / "Dockerfile").write_text(
            f"FROM node:20-alpine\nWORKDIR /app\nCOPY . .\nRUN npm install\nENV PORT={port}\nEXPOSE {port}\nCMD npm start\n")
    return folder


def run(folder: Path | str, action: str = "deploy") -> dict:
    metadata = ProposalMetadata(profile="nano", confidence=1, deploy_time_estimate="", cost_low_usd=0, cost_high_usd=0)
    state = {
        "project_path": str(folder), "target_environments": ["local"], "requested_action": action,
        "project_analysis": ProjectDetector().detect(Path(folder)), "messages": [], "errors": [],
        "architecture_proposal": ArchitectureProposal(provider="aws", region="us-east-1", metadata=metadata),
        "destroy_confirmations": {"local": "local"},
    }

    async def both():
        if action == "deploy":
            await generation_node(state)
        return await execution_mod.execution_node(state)
    return asyncio.run(both())["deployment_result"].environments["local"]


def containers(folder: Path) -> list[str]:
    name = yaml.safe_load((folder / ".aetherdeploy/docker-compose.yml").read_text())["name"]
    out = subprocess.run(["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={name}"],
                         capture_output=True, text=True)
    return out.stdout.split()


@pytest.fixture
def cleanup():
    folders: list[Path] = []
    yield folders
    for folder in folders:
        run(folder, "destroy")


def test_scn_012a_013a_014a_relative_path_and_app_uses_the_emulator(tmp_path, monkeypatch, cleanup):
    """REQ-012 SCN-012a, REQ-013 SCN-013a, REQ-014 SCN-014a"""
    for key, value in {"AWS_ACCESS_KEY_ID": "AKIAREALREALREALREAL", "AWS_SECRET_ACCESS_KEY": "real",
                       "AWS_PROFILE": "company", "AWS_ENDPOINT_URL_S3": "https://s3.amazonaws.com"}.items():
        monkeypatch.setenv(key, value)
    folder = node_project(tmp_path / "shop", 3210)
    cleanup.append(folder)
    monkeypatch.chdir(folder)
    result = run(".")
    assert result["success"], result
    assert any("aws_s3_bucket" in r for r in result["emulated"])
    seen = httpx.get("http://localhost:3210/aws", timeout=30)
    assert seen.status_code == 200, seen.text
    assert seen.json()["endpoint"].startswith("https://localhost:")
    assert seen.json()["buckets"], "the application sees the bucket Terraform created"


def test_scn_014b_fastapi_without_dockerfile(tmp_path, cleanup):
    """REQ-014 SCN-014b"""
    folder = tmp_path / "api"
    (folder / "app").mkdir(parents=True)
    (folder / "requirements.txt").write_text("fastapi\n")
    (folder / "app" / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n")
    cleanup.append(folder)
    result = run(folder)
    assert result["success"], result
    assert sorted(p.name for p in folder.iterdir()) == [".aetherdeploy", "app", "requirements.txt"]


def test_scn_014c_app_that_exits(tmp_path, cleanup):
    """REQ-014 SCN-014c"""
    folder = node_project(tmp_path / "broken", 3211, start="node missing.js")
    cleanup.append(folder)
    result = run(folder)
    assert not result["success"]
    assert "missing.js" in result["error"]
    assert containers(folder) == []


def test_scn_015_two_projects(tmp_path, cleanup):
    """REQ-015 SCN-015a SCN-015b SCN-015c"""
    a = node_project(tmp_path / "a" / "shop", 3212)
    b = node_project(tmp_path / "b" / "shop", 3213)
    clash = node_project(tmp_path / "c" / "shop", 3212)
    cleanup += [a, b]
    assert run(a)["success"] and run(b)["success"]
    refused = run(clash)
    assert not refused["success"] and "3212" in refused["error"]
    assert httpx.get("http://localhost:3212").text == httpx.get("http://localhost:3213").text == "hello"
    assert run(a, "destroy")["success"]
    assert containers(a) == [] and len(containers(b)) == 2
    assert httpx.get("http://localhost:3213").text == "hello"
    assert run(b)["success"], "deploying again replaces its own containers"
