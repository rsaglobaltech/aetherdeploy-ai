"""REQ-041 — Los datos se pueden recuperar y viajan cifrados."""
from __future__ import annotations

import re

import pytest

from aetherdeploy.agent.nodes.proposal import _apply_service_overrides
from aetherdeploy.providers.aws.services import find_option
from aetherdeploy.terraform.generator import TerraformGenerator

from .conftest import WITH_DATABASE, block, generate, propose, resources

CACHE = 'resource "aws_elasticache_replication_group" "main"'
SMALL, REPLICATED = "ElastiCache Redis", "ElastiCache Redis (replicated)"
# The profiles whose proposal includes a cache.
WITH_CACHE = WITH_DATABASE


def days_of_copies(main_tf: str) -> int:
    return int(re.search(r"backup_retention_period\s+= (\d+)", block(main_tf, 'resource "aws_rds_cluster" "main"')).group(1))


def size(main_tf: str) -> tuple[str, int]:
    cache = block(main_tf, CACHE)
    return re.search(r'node_type\s+= "(\S+)"', cache).group(1), int(re.search(r"num_cache_clusters\s+= (\d+)", cache).group(1))


@pytest.mark.parametrize("profile", WITH_DATABASE)
@pytest.mark.parametrize("env", ["prod", "release", "hotfix"])  # the mirrors are like prod: REQ-032
def test_scn_041a_prod_keeps_7_days_of_copies(profile, env):
    """REQ-041 SCN-041a — Copias de prod"""
    assert days_of_copies(generate(profile, env)) == 7


@pytest.mark.parametrize("env", ["feature", "integration"])
def test_scn_041b_the_others_keep_1_day(env):
    """REQ-041 SCN-041b — Copias de los demás entornos"""
    assert days_of_copies(generate("standard", env)) == 1


@pytest.mark.parametrize("env", ["feature", "integration", "release", "hotfix", "prod"])
@pytest.mark.parametrize("profile", WITH_CACHE)
def test_scn_041c_the_cache_is_encrypted(profile, env):
    """REQ-041 SCN-041c — Caché cifrada en todos los perfiles"""
    main_tf = generate(profile, env)
    cache = block(main_tf, CACHE)
    assert re.search(r"at_rest_encryption_enabled\s+= true", cache)
    assert re.search(r"transit_encryption_enabled\s+= true", cache)
    assert "aws_elasticache_cluster" not in resources(main_tf)
    assert 'redis_url = "rediss://' in main_tf and '"redis://' not in main_tf
    assert 'name = "REDIS_URL", value = local.redis_url' in block(main_tf, 'resource "aws_ecs_task_definition" "app"')


def test_scn_041c_a_small_project_keeps_its_small_cache_in_prod():
    """REQ-041 SCN-041c — encrypting it does not multiply its cost."""
    assert size(generate("small", "prod")) == ("cache.t4g.micro", 1)
    assert size(generate("large", "prod")) == ("cache.r7g.large", 2)
    assert size(generate("large", "feature")) == ("cache.t4g.micro", 1)


@pytest.mark.parametrize("profile,chosen,expected", [
    ("small", REPLICATED, ("cache.r7g.large", 2)), ("large", SMALL, ("cache.t4g.micro", 1))])
def test_scn_041c_the_other_size_can_still_be_chosen(profile, chosen, expected):
    """REQ-041 SCN-041c — and its cost follows."""
    proposal, refused = propose(profile), []
    assert len(_apply_service_overrides(proposal, [{"purpose": "cache", "service": chosen}], refused)) == 1 and not refused
    cache = next(s for s in proposal.services if s.purpose == "cache")
    option = find_option("cache", chosen)
    assert cache.estimated_monthly_cost == f"~${option['cost_low']}-{option['cost_high']}"
    assert size(TerraformGenerator().generate(proposal, "shop", "prod")["main.tf"]) == expected
