"""REQ-019 — El coste es el de lo propuesto."""
from __future__ import annotations

import re

import pytest

import aetherdeploy.agent.nodes.proposal as proposal_mod
from aetherdeploy.agent.nodes.proposal import _apply_service_overrides, _recalculate_total_cost, _without_figures
from aetherdeploy.providers.aws.services import find_option

from .conftest import PROFILES, propose
from safety.conftest import said


def cost(text: str) -> tuple[int, int]:
    return tuple(int(n) for n in re.search(r"\$(\d+)-(\d+)", text).groups())


def test_scn_019a_the_figure_of_the_ai_is_ignored():
    """REQ-019 SCN-019a"""
    proposal = propose("standard")
    refused: list[str] = []
    changes = _apply_service_overrides(proposal, [{
        "purpose": "cache", "service": "ElastiCache Redis (replicated)", "resource": "aws_elasticache_cluster",
        "justification": "only $1", "cost_range": "~$0-1", "saving_vs_default": "saves $999"}], refused)
    _recalculate_total_cost(proposal)
    cache = next(s for s in proposal.services if s.purpose == "cache")
    option = find_option("cache", "ElastiCache Redis (replicated)")
    assert refused == [] and len(changes) == 1 and "999" not in changes[0]
    assert cache.terraform_resource == option["resource"] == "aws_elasticache_replication_group"
    assert cost(cache.estimated_monthly_cost) == (option["cost_low"], option["cost_high"])
    assert "$1" not in cache.justification


def test_scn_019a_the_prose_of_the_ai_carries_no_figures():
    """REQ-019 SCN-019a"""
    assert _without_figures("Aurora fits. It costs $5/month! Good.") == "Aurora fits. Good."


def test_scn_019a_the_person_never_reads_a_figure_of_the_ai(monkeypatch, talk, controls, aws_credentials, project):
    """REQ-019 SCN-019a"""
    class Backend:
        async def complete_json(self, messages, system=None):
            return {"rationale": "Containers fit. You save $777 a month.",
                    "security_notes": ["Rotate the keys. It costs $778."], "scalability_notes": ["Only $779."]}

    monkeypatch.setattr(proposal_mod.LLMBackendFactory, "create", lambda *a, **k: Backend())
    told = said(talk("deploy to prod"))
    assert "Containers fit." in told, "the answer of the AI did arrive"
    assert not re.search(r"77[789]", told)


@pytest.mark.parametrize("profile", PROFILES)
def test_scn_019b_the_total_is_the_sum(profile):
    """REQ-019 SCN-019b"""
    proposal = propose(profile)
    options = [find_option(s.purpose, s.service_name) for s in proposal.services]
    assert None not in options, "every proposed service has its cost in the catalog"
    total = (sum(o["cost_low"] for o in options), sum(o["cost_high"] for o in options))
    assert cost(proposal.total_estimated_cost) == total
    assert (proposal.metadata.cost_low_usd, proposal.metadata.cost_high_usd) == total
    assert [cost(s.estimated_monthly_cost) for s in proposal.services] == [(o["cost_low"], o["cost_high"]) for o in options]
