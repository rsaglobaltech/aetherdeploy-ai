"""REQ-021 — La única entrada es HTTPS."""
from __future__ import annotations

import json
import re
import shutil

import pytest

from aetherdeploy.agent.nodes.execution import _extract_endpoints
from aetherdeploy.policy.checker import run_policy_gate

from .conftest import PROFILES, WITH_SERVER, block, generate


@pytest.mark.parametrize("profile", PROFILES)
def test_scn_021a_the_address_is_https(profile):
    """REQ-021 SCN-021a"""
    main_tf = generate(profile)
    url = block(main_tf, 'output "site_url"' if profile == "nano" else 'output "app_url"')
    assert '"https://${aws_cloudfront_distribution.' in url
    assert "http://" not in main_tf


def test_scn_021a_the_result_shows_that_address():
    """REQ-021 SCN-021a"""
    for name in ("app_url", "site_url"):
        assert _extract_endpoints(json.dumps({name: {"value": "https://d1.cloudfront.net"}})) == ["https://d1.cloudfront.net"]


@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_021b_http_is_redirected(profile):
    """REQ-021 SCN-021b"""
    entry = block(generate(profile), 'resource "aws_cloudfront_distribution" "app"')
    assert re.search(r'viewer_protocol_policy\s+= "redirect-to-https"', entry)
    assert re.search(r"vpc_origin_id = aws_cloudfront_vpc_origin\.app\.id", entry)


@pytest.mark.parametrize("env", ["feature", "hotfix", "prod"])
@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_021c_the_balancer_is_private(profile, env):
    """REQ-021 SCN-021c"""
    main_tf = generate(profile, env)
    assert re.search(r"internal\s+= true", block(main_tf, 'resource "aws_lb" "main"'))
    ingress = [b for b in re.findall(r"ingress \{(.*?)\n  \}", main_tf, re.DOTALL)]
    assert ingress and not any("cidr_blocks" in rule for rule in ingress), "nobody enters by address"
    assert "prefix_list_ids" in block(main_tf, 'resource "aws_security_group" "alb"')


@pytest.mark.skipif(not shutil.which("checkov"), reason="needs Checkov; CI installs it")
@pytest.mark.parametrize("profile", PROFILES)
def test_scn_021c_checkov_blocks_no_profile(profile, tmp_path):
    """REQ-021 SCN-021c"""
    (tmp_path / "main.tf").write_text(generate(profile), encoding="utf-8")
    result = run_policy_gate(tmp_path, enable_tfsec=False)
    assert result.report.tools_run == ["checkov"], result.report
    assert not result.blocked, [f.rule_id for f in result.blocked_by]
    assert "CKV_AWS_260" not in {f.rule_id for f in result.report.findings}
