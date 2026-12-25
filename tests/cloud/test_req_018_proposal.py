"""REQ-018 — Se crea lo que se propone."""
from __future__ import annotations

import pytest

from aetherdeploy.agent.nodes.proposal import _apply_service_overrides
from aetherdeploy.models import ServiceRecommendation
from aetherdeploy.providers.aws.provider import AWSProvider
from aetherdeploy.providers.aws.services import SERVICE_ALTERNATIVES

from .conftest import PROFILES, generate, propose, resources
from safety.conftest import generated, said

RETIRED = {"aws_eks_cluster", "aws_dynamodb_table", "aws_db_instance", "aws_elasticache_serverless_cache",
           "aws_cloudwatch_event_bus"}


@pytest.mark.parametrize("profile", PROFILES)
def test_scn_018a_everything_proposed_is_generated(profile):
    """REQ-018 SCN-018a"""
    proposal, created = propose(profile), resources(generate(profile))
    names = {s.terraform_resource for s in proposal.services} - {"aws_vpc"}
    assert names <= created
    if profile not in ("nano", "micro", "small"):
        assert {"aws_rds_cluster", "aws_sqs_queue"} <= names, "the profile proposes what the project needs"


def test_scn_018a_every_alternative_of_the_catalog_can_be_generated():
    """REQ-018 SCN-018a — nothing in the catalog lacks a template."""
    offered = {option["resource"] for options in SERVICE_ALTERNATIVES.values() for option in options}
    assert not offered & RETIRED
    created = set().union(*(resources(generate(p)) for p in PROFILES), {"aws_vpc"})
    assert offered <= created


def test_scn_018a_a_service_without_template_stops_everything(monkeypatch, talk, controls, aws_credentials, project):
    """REQ-018 SCN-018a"""
    original = AWSProvider.recommend_architecture

    def with_one_more(self, *args, **kwargs):
        proposal = original(self, *args, **kwargs)
        proposal.services.append(ServiceRecommendation("DynamoDB", "extra", "", "", "aws_dynamodb_table"))
        return proposal

    monkeypatch.setattr(AWSProvider, "recommend_architecture", with_one_more)
    told = said(talk("deploy to prod", {"type": "confirm", "value": True}))
    assert "aws_dynamodb_table" in told
    assert generated(project) == [] and controls == []


@pytest.mark.parametrize("override", [
    {"purpose": "database", "service": "DynamoDB On-Demand", "resource": "aws_dynamodb_table", "cost_range": "~$0-25"},
    {"purpose": "database", "service": "Spanner", "resource": "google_spanner_instance"},
    {"purpose": "database", "service": "WAF + Shield Standard", "resource": "aws_wafv2_web_acl"},
])
def test_scn_018b_the_ai_cannot_choose_what_cannot_be_created(override):
    """REQ-018 SCN-018b"""
    proposal = propose("small")
    before = [(s.service_name, s.terraform_resource, s.estimated_monthly_cost) for s in proposal.services]
    refused: list[str] = []
    assert _apply_service_overrides(proposal, [override], refused) == []
    assert [(s.service_name, s.terraform_resource, s.estimated_monthly_cost) for s in proposal.services] == before
    assert len(refused) == 1 and override["service"] in refused[0]


def test_scn_018b_a_catalog_entry_without_template_is_refused_too(monkeypatch):
    """REQ-018 SCN-018b — being in the catalog is not enough: the template decides."""
    entry = {**SERVICE_ALTERNATIVES["database"][0], "service": "DynamoDB", "resource": "aws_dynamodb_table"}
    monkeypatch.setitem(SERVICE_ALTERNATIVES, "database", [*SERVICE_ALTERNATIVES["database"], entry])
    proposal, refused = propose("small"), []
    assert _apply_service_overrides(proposal, [{"purpose": "database", "service": "DynamoDB"}], refused) == []
    assert len(refused) == 1 and "aws_rds_cluster" in {s.terraform_resource for s in proposal.services}


def test_scn_018b_the_reason_reaches_the_person(monkeypatch, talk, controls, aws_credentials, project):
    """REQ-018 SCN-018b"""
    class Backend:
        async def complete_json(self, messages, system=None):
            return {"service_overrides": [{"purpose": "compute", "service": "EKS Fargate", "resource": "aws_eks_cluster"}]}

    import aetherdeploy.agent.nodes.proposal as proposal_mod
    monkeypatch.setattr(proposal_mod.LLMBackendFactory, "create", lambda *a, **k: Backend())
    told = said(talk("deploy to prod"))
    assert "EKS Fargate" in told and "cannot create" in told


@pytest.fixture
def two_apps(tmp_path):
    folder = tmp_path / "mono"
    folder.mkdir()
    (folder / "package.json").write_text('{"name": "mono", "workspaces": ["api", "web"]}')
    for name in ("api", "web"):
        (folder / name).mkdir(parents=True)
        (folder / name / "package.json").write_text('{"name": "x", "dependencies": {"express": "4"}}')
        (folder / name / "Dockerfile").write_text("FROM node:20\n")
    return folder


def test_scn_018c_several_applications_are_refused(talk, controls, aws_credentials, two_apps):
    """REQ-018 SCN-018c"""
    told = said(talk("deploy to prod", {"type": "confirm", "value": True}, path=two_apps))
    assert "api" in told and "web" in told and "one application" in told
    assert generated(two_apps) == [] and controls == []


def test_scn_018c_a_worker_in_compose_is_another_application(talk, controls, aws_credentials, project):
    """REQ-018 SCN-018c"""
    (project / "docker-compose.yml").write_text(
        "services:\n  api: {build: .}\n  worker: {build: ., command: node worker.js}\n  db: {image: 'postgres:16'}\n")
    told = said(talk("deploy to prod", {"type": "confirm", "value": True}))
    assert "api, worker" in told and "db" not in told.split("api, worker")[0][-40:]
    assert generated(project) == []


def test_scn_018c_folders_of_one_image_are_one_application(talk, controls, aws_credentials, two_apps):
    """REQ-018 SCN-018c — a root Dockerfile builds the whole repository."""
    (two_apps / "Dockerfile").write_text("FROM node:20\n")
    talk("deploy to prod", {"type": "confirm", "value": True}, path=two_apps)
    assert "terraform apply:prod" in controls
