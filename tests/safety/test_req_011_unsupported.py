"""REQ-011 — Un destino sin soporte se rechaza."""
from __future__ import annotations

import pytest
from typer.testing import CliRunner

from aetherdeploy.cli import app
from aetherdeploy.models import ProjectAnalysis
from aetherdeploy.providers.aws.provider import AWSProvider
from aetherdeploy.sdk import AetherDeploy

from .conftest import generated, of_type, said


@pytest.mark.parametrize("scenario, provider", [("SCN-011a", "azure"), ("SCN-011b", "gcp")])
def test_scn_011ab_other_clouds_are_rejected(talk, terraform, project, scenario, provider):
    """REQ-011 SCN-011a SCN-011b"""
    for messages in ([f"deploy to prod on {provider}"], ["/init", f"deploy to prod on {provider}"]):
        events = talk(*messages)
        assert "only AWS is available" in said(events)
        assert of_type(events, "waiting_confirmation") == []

    result = CliRunner().invoke(
        app, ["deploy", "x", "-p", str(project), "--env", "prod", "--provider", provider, "--dry-run"])
    assert result.exit_code != 0 and "only AWS is available" in result.output
    assert generated(project) == [] and terraform.calls == []


@pytest.mark.parametrize("provider", ["azure", "gcp"])
async def test_scn_011ab_sdk(terraform, project, provider):
    """REQ-011 SCN-011a SCN-011b"""
    with pytest.raises(ValueError, match="only AWS is available"):
        await AetherDeploy(provider=provider).deploy(project=str(project), environments=["prod"], dry_run=True)
    assert generated(project) == []


def test_scn_011c_microservices_use_ecs():
    """REQ-011 SCN-011c"""
    analysis = ProjectAnalysis(primary_language="Node.js", architecture="microservices",
                               infrastructure_hints=["multi-service"])
    proposal = AWSProvider().recommend_architecture(analysis, ["prod"])
    compute = next(s for s in proposal.services if s.purpose == "compute")
    assert "ECS Fargate" in compute.service_name


@pytest.mark.parametrize("target", [{"preferred_provider": "gcp"}, {"target_environments": ["staging"]},
                                    {"target_environments": []}])
async def test_scn_011_the_graph_rejects_it_whoever_calls(project, target):
    """REQ-011 SCN-011a SCN-011b"""
    from aetherdeploy.agent.graph import build_graph

    graph, config = build_graph(), {"configurable": {"thread_id": "direct"}}
    state = {"project_path": str(project), "target_environments": ["prod"], "requested_action": "deploy", **target}
    async for _ in graph.astream(state, config):
        pass
    final = graph.get_state(config)
    assert final.values["current_step"] == "request_rejected"
    assert final.next == () and "architecture_proposal" not in final.values
