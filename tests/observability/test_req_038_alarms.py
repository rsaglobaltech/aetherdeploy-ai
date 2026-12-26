"""REQ-038 — Un fallo en prod avisa a una persona."""
from __future__ import annotations

import json
import re

import pytest

from aetherdeploy.github import setup
from aetherdeploy.observability import _sanitize
from aetherdeploy.secrets.external import redact, supplied
from cloud.conftest import EVERYTHING, WITH_SERVER, block, generate, propose, resources
from environments.test_req_028_version import validated  # noqa: F401 — fixture
from safety.conftest import of_type, said

YES = {"type": "confirm", "value": True}
ADDRESS = "team@example.com"
MATTERS = {"has-database": {"database-cpu", "database-memory"}, "has-cache": {"cache-memory"}, "has-queue": {"failed-messages"}}


def alarms(main_tf: str) -> set[str]:
    watched = main_tf[main_tf.index("  watched = {"):main_tf.index('resource "aws_cloudwatch_metric_alarm" "watched"')]
    return {"errors", *re.findall(r"^    ([\w-]+) = \{$", watched, re.MULTILINE)}


def tells(main_tf: str) -> bool:
    """Whether every alarm sends its notice to the subscribed address."""
    everyone = [block(main_tf, f'resource "aws_cloudwatch_metric_alarm" "{n}"') for n in re.findall(r'"aws_cloudwatch_metric_alarm" "(\w+)"', main_tf)]
    return all(re.search(r"alarm_actions\s+= aws_sns_topic\.alerts\[\*\]\.arn", one) for one in everyone) \
        and re.search(r"endpoint\s+= var\.alert_email", block(main_tf, 'resource "aws_sns_topic_subscription" "alerts"')) is not None


def test_scn_038a_a_server_with_everything():
    """REQ-038 SCN-038a — Una aplicación con base de datos y cola"""
    main_tf = generate("standard", hints=["has-database", "has-queue"])
    assert alarms(main_tf) == {"errors", "slow", "down", "database-cpu", "database-memory", "failed-messages"}
    assert tells(main_tf)


@pytest.mark.parametrize("missing", sorted(MATTERS))
def test_scn_038a_only_what_the_project_has(missing):
    """REQ-038 SCN-038a"""
    main_tf = generate("large", hints=[h for h in EVERYTHING if h != missing])
    assert alarms(main_tf) == {"errors", "slow", "down"} | set().union(*(a for h, a in MATTERS.items() if h != missing))


@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_038a_no_copy_answering_is_an_alarm_even_without_data(profile):
    """REQ-038 SCN-038a"""
    main_tf = generate(profile)
    down = main_tf[main_tf.index("    down = {"):]
    assert 'missing = "breaching"' in down[:down.index("}\n    }")]


def test_scn_038b_a_static_site():
    """REQ-038 SCN-038b — Un sitio estático"""
    main_tf = generate("nano", hints=[])
    assert len(re.findall(r'^resource "aws_cloudwatch_metric_alarm"', main_tf, re.MULTILINE)) == 1 and tells(main_tf)
    alarm = block(main_tf, 'resource "aws_cloudwatch_metric_alarm" "errors"')
    assert "5xxErrorRate" in alarm and 'region              = "us-east-1"' in alarm
    assert not re.search(r"AWS/(RDS|SQS|ElastiCache|ApplicationELB)", main_tf)


@pytest.mark.parametrize("env", ["release", "hotfix", "feature", "integration"])
def test_scn_038c_only_prod_gives_an_address(tmp_path, monkeypatch, env):
    """REQ-038 SCN-038c — Release no envía correos"""
    import os
    monkeypatch.setenv("TF_VAR_alert_email", ADDRESS)  # left there by the person
    with supplied(tmp_path, propose("nano", []), env):
        assert "TF_VAR_alert_email" not in os.environ
    with supplied(tmp_path, propose("nano", []), "prod"):
        assert os.environ["TF_VAR_alert_email"] == ADDRESS
    assert "TF_VAR_alert_email" not in os.environ


@pytest.mark.parametrize("profile", ["nano", *WITH_SERVER])
def test_scn_038c_the_same_alarms_as_prod(profile):
    """REQ-038 SCN-038c"""
    hints = [] if profile == "nano" else None
    release, prod = generate(profile, "release", hints), generate(profile, "prod", hints)
    start = "# ── Alarm"
    assert release[release.index(start):].replace('"release"', '"prod"') == prod[prod.index(start):]
    assert re.search(r'count\s+= nonsensitive\(var\.alert_email != ""\) \? 1 : 0', release), "without an address there is no notice"
    assert re.search(r"length\(aws_sns_topic\.alerts\)", release)


@pytest.mark.parametrize("address,told", [("", "Set AETHER_ALERT_EMAIL"), ("  ", "Set AETHER_ALERT_EMAIL"), ("team", "is not an email address")])
def test_scn_038d_prod_without_an_address(validated, talk, cloud, terraform, monkeypatch, address, told):  # noqa: F811
    """REQ-038 SCN-038d — Prod sin dirección de avisos"""
    validated("tag", "v1.6.0")
    monkeypatch.setenv("AETHER_ALERT_EMAIL", address)
    before = len(cloud.controls)
    assert told in said(of_type(talk("deploy to prod", YES, YES), "error"))
    assert "prod" not in terraform.ran("plan") + terraform.ran("apply") and len(cloud.controls) == before


def test_scn_038d_the_others_do_not_need_it(repo, talk, cloud, monkeypatch):  # noqa: F811
    """REQ-038 SCN-038d"""
    monkeypatch.delenv("AETHER_ALERT_EMAIL")
    repo.branch("release/1.6.0", "main")
    assert "v1.6.0 is validated" in said(talk("deploy to release", YES, YES))


def test_scn_038e_the_address_is_nowhere(project, monkeypatch):
    """REQ-038 SCN-038e — La dirección no queda a la vista"""
    monkeypatch.setenv("AETHER_ALERT_EMAIL", ADDRESS)
    target = setup.Target("acme/shop", "repo:acme/shop", {"test": "1" * 12, "prod": "2" * 12}, "a" * 40)
    monkeypatch.setattr(setup, "git", lambda *args: "")
    files = setup.files_for(project, propose("small"), target)
    assert ADDRESS not in "".join(files.values()) + "".join(generate(p, "prod") for p in WITH_SERVER)
    plan = files[".github/workflows/aetherdeploy-plan.yml"]
    assert "AETHER_ALERT_EMAIL: ${{ secrets.AETHER_ALERT_EMAIL }}" in plan
    assert "| `prod-plan` | `AETHER_ALERT_EMAIL` |" in files[".github/aetherdeploy/README.md"]
    assert ADDRESS not in redact(f"sent to {ADDRESS}") and ADDRESS not in json.dumps(_sanitize({"a": f"to {ADDRESS}"}))
    for profile in ("nano", "small"):
        assert "sensitive = true" in block(generate(profile, hints=[] if profile == "nano" else None), 'variable "alert_email"')


def test_scn_038e_the_result_says_to_accept_the_email(validated, talk, cloud):  # noqa: F811
    """REQ-038 SCN-038e"""
    validated("tag", "v1.6.0")
    assert "confirmation email" in said(talk("deploy to prod", YES, YES))


def test_scn_038a_its_permissions(project, monkeypatch):
    """REQ-038 SCN-038a: el despliegue puede crear sus alarmas, y no tocar las de otro entorno."""
    from environments.test_req_031_github import allows, arn
    target = setup.Target("acme/shop", "repo:acme/shop", {"test": "1" * 12, "prod": "2" * 12}, "a" * 40)
    monkeypatch.setattr(setup, "git", lambda *args: "")
    monkeypatch.setattr(setup, "project_slug", lambda path: "shop")
    monkeypatch.setattr(setup, "resource_project", lambda path, label: "shop")
    files = setup.files_for(project, propose("small"), target)
    policy = {env: json.loads(files[f".github/aetherdeploy/aws/{where}/policies/{env}.json"])
              for env, where in (("prod", "prod"), ("prod-plan", "prod"), ("release", "prod"), ("feature", "test"))}

    def things(env):
        name, account = f"shop-{env}", "2" * 12
        return [("cloudwatch:PutMetricAlarm", arn("cloudwatch", f"alarm:{name}-errors", account)),
                ("cloudwatch:PutDashboard", f"arn:aws:cloudwatch::{account}:dashboard/{name}"),
                ("sns:CreateTopic", arn("sns", f"{name}-alerts", account)), ("sns:Subscribe", arn("sns", f"{name}-alerts", account)),
                ("sns:Unsubscribe", arn("sns", f"{name}-alerts", account))]
    for action, thing in things("prod"):
        assert allows(policy["prod"], action, thing), action
        for other in ("prod-plan", "release", "feature"):
            assert not allows(policy[other], action, thing), (other, action)
    for action, thing in things("release"):
        assert allows(policy["release"], action, thing) and not allows(policy["prod"], action, thing)
    for action, thing in (("cloudwatch:GetDashboard", things("prod")[1][1]), ("sns:GetTopicAttributes", things("prod")[2][1])):
        assert allows(policy["prod-plan"], action, thing), "the plan compares them"


def test_no_alarm_resource_in_a_working_branch():
    """REQ-038 SCN-038c"""
    for env in ("feature", "integration", "local"):
        assert not resources(generate("large", env)) & {"aws_cloudwatch_metric_alarm", "aws_sns_topic", "aws_cloudwatch_dashboard"}
