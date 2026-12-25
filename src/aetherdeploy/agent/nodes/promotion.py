"""Production promotion node — second HIL after a release or hotfix deployment.

The graph interrupts *before* this node (interrupt_before=["promotion"]) so
that the caller (CLI or SDK) can ask the user:

    "The version works in its mirror of prod.
     Promote to production? (y/n)"

If the user approves → current_step = "promote_approved" → the graph routes
back to the credentials check and generation for prod, so production gets its
own Terraform and every control of a direct deployment.

If the user rejects → current_step = "promote_rejected" → the graph ends.
"""
from __future__ import annotations

from ..state import AetherState


async def promotion_node(state: AetherState) -> dict:
    """Processes the promotion decision the user made after the interrupt.

    This node runs *after* the interrupt, once the caller has
    updated the state with ``promoted_to_prod=True/False``.
    """
    promoted = state.get("promoted_to_prod")

    if promoted is True:
        return {
            "current_step": "promote_approved",
            "target_environments": ["prod"],
            "plans": {},
            "approved_plans": {},
            "deployment_result": None,
            "messages": [
                *state.get("messages", []),
                {
                    "role": "assistant",
                    "content": (
                        "Promotion to production approved. "
                        "Generating the prod infrastructure and running its controls..."
                    ),
                },
            ],
        }

    # Rejected or no response → terminate
    return {
        "current_step": "promote_rejected",
        "messages": [
            *state.get("messages", []),
            {
                "role": "assistant",
                "content": (
                    "Promotion canceled. The environment remains active. To publish the version later, "
                    "merge it into main, create its tag vX.Y.Z there and deploy that tag to prod."
                ),
            },
        ],
    }
