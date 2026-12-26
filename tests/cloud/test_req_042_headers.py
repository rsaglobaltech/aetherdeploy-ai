"""REQ-042 — El navegador recibe cabeceras de seguridad."""
from __future__ import annotations

import pytest

from .conftest import WITH_SERVER, block, generate

POLICY = 'data "aws_cloudfront_response_headers_policy" "security" { name = "Managed-SecurityHeadersPolicy" }'
USED = "response_headers_policy_id = data.aws_cloudfront_response_headers_policy.security.id"


def entry(main_tf: str, name: str) -> str:
    """What the HTTPS address does with every request."""
    distribution = " ".join(block(main_tf, f'resource "aws_cloudfront_distribution" "{name}"').split())
    return distribution[distribution.index("default_cache_behavior {"):distribution.index("restrictions {")]


@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_042a_an_application_sends_them(profile):
    """REQ-042 SCN-042a — Una aplicación con servidor"""
    main_tf = generate(profile)
    assert POLICY in main_tf and USED in entry(main_tf, "app")


def test_scn_042b_a_static_site_sends_them():
    """REQ-042 SCN-042b — Un sitio estático"""
    main_tf = generate("nano", hints=[])
    assert POLICY in main_tf and USED in entry(main_tf, "site")
