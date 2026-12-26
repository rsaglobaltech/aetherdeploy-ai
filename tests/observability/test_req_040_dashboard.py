"""REQ-040 — Cada entorno estable tiene un panel."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

import aetherdeploy.agent.nodes.execution as execution_mod
from aetherdeploy.machine import result_of
from aetherdeploy.models import ApplicationTopology, DeploymentResult
from aetherdeploy.providers.aws.provider import AWSProvider
from aetherdeploy.providers.aws.services import MONITORING, find_option
from aetherdeploy.terraform.generator import TerraformGenerator, missing_services
from cloud.conftest import PROFILES, WITH_SERVER, block, generate, resources
from cloud.test_req_024_rollback import NEW, FakeEcs, shop  # noqa: F401 — fixture

URL = "https://us-east-1.console.aws.amazon.com/cloudwatch/home?region=us-east-1#dashboards/dashboard/shop-prod"


@pytest.mark.parametrize("env", ["prod", "release", "hotfix"])
@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_040a_what_it_shows(profile, env):
    """REQ-040 SCN-040a — El panel de prod"""
    main_tf = generate(profile, env)
    charts = main_tf[main_tf.index("  charts = ["):main_tf.index('resource "aws_cloudwatch_dashboard" "main"')]
    for metric in ("RequestCount", "HTTPCode_Target_5XX_Count", "TargetResponseTime", "HealthyHostCount"):
        assert metric in charts
    assert ("DatabaseConnections" in charts) == ("aws_rds_cluster" in resources(main_tf))
    assert "local.charts" in block(main_tf, 'resource "aws_cloudwatch_dashboard" "main"')


def test_scn_040a_the_result_has_its_address(shop, terraform, monkeypatch):  # noqa: F811
    """REQ-040 SCN-040a"""
    from aetherdeploy.providers.aws import running
    monkeypatch.setattr(running, "_client", lambda region: FakeEcs(NEW))
    outputs = json.dumps({"app_url": {"value": "https://a.cloudfront.net"}, "dashboard_url": {"value": URL}})
    monkeypatch.setattr(terraform, "output", lambda tf_dir: SimpleNamespace(stdout=outputs), raising=False)
    result = asyncio.run(execution_mod._deploy_prod(shop, None, SimpleNamespace(region="us-east-1"), "prod"))
    assert result["success"] and result["dashboard"] == URL and result["endpoints"] == ["https://a.cloudfront.net"]
    told = result_of({"project_path": str(shop), "target_environments": ["prod"],
                      "deployment_result": DeploymentResult(success=True, environments={"prod": result})})
    assert told["environments"][0]["dashboard"] == URL


@pytest.mark.parametrize("profile", PROFILES)
def test_scn_040b_feature_has_none(profile):
    """REQ-040 SCN-040b — Feature no tiene panel"""
    main_tf = generate(profile, "feature", hints=[] if profile == "nano" else None)
    assert not resources(main_tf) & {"aws_cloudwatch_dashboard", "aws_cloudwatch_metric_alarm"} and "dashboard_url" not in main_tf


def proposal(*envs, profile="small"):
    topology = ApplicationTopology(project_name="shop", profile=profile, service_count=1, services=[],
                                   all_hints=["has-database"], has_compose=False, compose_service_count=0)
    return AWSProvider().recommend_architecture(topology.as_project_analysis(), list(envs), topology=topology)


@pytest.mark.parametrize("env", ["prod", "release", "hotfix"])
@pytest.mark.parametrize("profile", PROFILES)
def test_scn_040c_the_cost_includes_them(profile, env):
    """REQ-040 SCN-040c — El coste los incluye"""
    with_it, without = proposal(env, profile=profile), proposal("feature", profile=profile)
    option = find_option("monitoring", MONITORING)
    assert [s.service_name for s in with_it.services] == [*(s.service_name for s in without.services), MONITORING]
    assert with_it.metadata.cost_high_usd == without.metadata.cost_high_usd + option["cost_high"]
    assert option["cost_high"] >= 3 + 0.1 * 8, "one dashboard and its alarms, without the free ones"


def test_scn_040c_a_working_branch_beside_prod_can_be_generated():
    """REQ-040 SCN-040c"""
    both = proposal("feature", "prod")
    feature = TerraformGenerator().generate(both, "shop", "feature")["main.tf"]
    assert missing_services(both, feature, "feature") == [] and missing_services(both, feature, "prod") == ["aws_cloudwatch_dashboard"]
