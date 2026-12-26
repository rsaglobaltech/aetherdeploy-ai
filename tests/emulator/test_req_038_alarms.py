"""REQ-038 and REQ-040 with real Terraform and AWS Emulator: alarms, their notice and the dashboard."""
from __future__ import annotations

import json

import pytest

from aetherdeploy.models import ApplicationTopology
from aetherdeploy.providers.aws.provider import AWSProvider
from aetherdeploy.terraform.generator import TerraformGenerator
from aetherdeploy.terraform.runner import TerraformRunner

from .test_req_016_templates import emulator  # noqa: F401 — fixture
from .test_req_022_prod import aws, ok, prod

ADDRESS = "team@example.com"


def site(folder):
    topology = ApplicationTopology(project_name="shop", profile="nano", service_count=1, services=[], all_hints=[],
                                   has_compose=False, compose_service_count=0)
    proposal = AWSProvider().recommend_architecture(topology.as_project_analysis(), ["prod"], topology=topology)
    (folder / "main.tf").write_text(TerraformGenerator().generate(proposal, "shop", "prod")["main.tf"], encoding="utf-8")
    return folder


@pytest.mark.parametrize("profile,expected", [
    ("small", {"errors", "slow", "down", "database-cpu", "database-memory", "cache-memory"}),
    ("nano", {"errors"}),
])
def test_scn_038a_040a_prod_is_watched(profile, expected, emulator, tmp_path):  # noqa: F811
    """REQ-038 SCN-038a SCN-038b, REQ-040 SCN-040a"""
    tf_dir = site(tmp_path) if profile == "nano" else prod(profile, tmp_path)
    terraform = TerraformRunner(env={**emulator.terraform_environment("us-east-1"), "TF_VAR_alert_email": ADDRESS})
    ok(terraform.init(tf_dir))
    applied = ok(terraform.apply(tf_dir, auto_approve=True))
    again = ok(terraform.plan(tf_dir))
    assert "No changes." in again.stdout, again.stdout[-6000:]
    assert ADDRESS not in applied.stdout + again.stdout

    alarms = {a["AlarmName"]: a for a in aws(emulator, "cloudwatch").describe_alarms()["MetricAlarms"]}
    assert set(alarms) == {f"shop-prod-{name}" for name in expected}
    topic = aws(emulator, "sns").list_topics()["Topics"][0]["TopicArn"]
    assert all(a["AlarmActions"] == [topic] for a in alarms.values())
    told = aws(emulator, "sns").list_subscriptions_by_topic(TopicArn=topic)["Subscriptions"]
    assert [(s["Protocol"], s["Endpoint"]) for s in told] == [("email", ADDRESS)]
    body = json.loads(aws(emulator, "cloudwatch").get_dashboard(DashboardName="shop-prod")["DashboardBody"])
    assert body["widgets"][0]["type"] == "alarm" and len(body["widgets"][0]["properties"]["alarms"]) == len(expected)
    outputs = json.loads(terraform.output(tf_dir).stdout)
    assert outputs["dashboard_url"]["value"].endswith("#dashboards/dashboard/shop-prod")

    # Without an address, as in release: the same alarms and no notice.
    quiet = TerraformRunner(env=emulator.terraform_environment("us-east-1"))
    ok(quiet.apply(tf_dir, auto_approve=True))
    assert all(a["AlarmActions"] == [] for a in aws(emulator, "cloudwatch").describe_alarms()["MetricAlarms"])
