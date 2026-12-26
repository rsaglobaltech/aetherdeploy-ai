"""What the person decided about the plans of release, hotfix or prod.

The graph interrupts before this node, with the plans in ``state["plans"]``.
"""
from __future__ import annotations

from ..state import AetherState


async def plan_approval_node(state: AetherState) -> dict:
    plans, messages = state.get("plans") or {}, state.get("messages", [])
    if state.get("plan_approved") is True:
        return {"current_step": "plan_approved", "approved_plans": {env: plan["id"] for env, plan in plans.items()},
                "plan_approved": None}
    commands = "\n".join(f"  aetherdeploy apply {plan['id']} --env {env}" for env, plan in plans.items())
    told = f"Nothing was applied. To apply it later, within 24 hours:\n{commands}"
    return {"current_step": "plan_rejected", "plan_approved": None,
            "messages": [*messages, {"role": "assistant", "content": told}]}
