from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Literal

# Env var honored by build_graph() — set by the CLI when --persist is passed.
# Lets call sites that don't directly construct the checkpointer (legacy paths
# in cli.py) still get persistence without threading a parameter through every
# function. Documented in MEJORAS.md §1.2.
_ENV_PERSIST_PATH = "AETHER_CHECKPOINT_PATH"

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, StateGraph

from ..environments import MIRRORS
from ..models import (
    ApplicationTopology,
    ArchitectureProposal,
    Decision,
    DeploymentResult,
    EnvironmentConfig,
    LanguageAnalysis,
    ProjectAnalysis,
    ProposalMetadata,
    ServiceRecommendation,
    ServiceSummary,
)
from ..observability import traced_node
from ..versions import Version
from .checkpoint import AsyncCapableSqliteSaver

# LangGraph 1.x serializa dataclasses en checkpoints con msgpack ext-types.
# Registrarlas explícitamente evita warnings en stderr y deja el CLI compatible
# con LANGGRAPH_STRICT_MSGPACK=true.
_SERDE = JsonPlusSerializer(
    allowed_msgpack_modules=[
        ApplicationTopology,
        ArchitectureProposal,
        Decision,
        DeploymentResult,
        EnvironmentConfig,
        LanguageAnalysis,
        ProjectAnalysis,
        ProposalMetadata,
        ServiceRecommendation,
        ServiceSummary,
        Version,
    ],
)

from .nodes import (
    analysis_node,
    build_node,
    confirmation_node,
    cost_node,
    discovery_node,
    execution_node,
    credentials_node,
    deployable_node,
    enforced_policy_node,
    generation_node,
    migration_node,
    plan_approval_node,
    preflight_node,
    promotion_node,
    record_node,
    proposal_node,
    request_node,
    secrets_node,
)
from .state import AetherState


def _route_after_request(state: AetherState) -> Literal["discovery", "__end__"]:
    """Stop before analysing when the environment or the provider is not valid."""
    return "__end__" if state.get("current_step") == "request_rejected" else "discovery"


def _route_after_credentials(state: AetherState) -> Literal["generation", "execution", "__end__"]:
    """Generate nothing for a real environment without credentials, nor for a plan that is already approved."""
    if state.get("current_step") != "credentials_error" and state.get("approved_plans"):
        return "execution"
    return "__end__" if state.get("current_step") == "credentials_error" else "generation"


def _route_after_discovery(state: AetherState) -> Literal["analysis", "__end__"]:
    if state.get("current_step") == "discovery_needs_github":
        return "__end__"
    return "analysis"


def _route_after_deployable(state: AetherState) -> Literal["proposal", "__end__"]:
    """Propose nothing for a project that a real environment could not run."""
    return "__end__" if state.get("current_step") == "not_deployable_error" else "proposal"


def _route_after_proposal(state: AetherState) -> Literal["confirmation", "__end__"]:
    if state.get("requested_action") == "init":
        return "__end__"
    return "confirmation"


def _route_after_confirmation(state: AetherState) -> Literal["credentials", "proposal", "__end__"]:
    step = state.get("current_step", "")
    if step == "confirmed":
        return "credentials"
    if step == "needs_revision":
        return "proposal"
    return "__end__"


def _route_after_generation(state: AetherState) -> Literal["secrets", "__end__"]:
    """Stop when the template cannot create what was approved."""
    return "__end__" if state.get("current_step") == "generation_error" else "secrets"


def _route_after_policy(state: AetherState) -> Literal["cost", "execution", "__end__"]:
    """Stop when the policy gate blocked the deploy; a plan goes on to Terraform."""
    if state.get("requested_action") == "plan":
        return "execution"
    if state.get("current_step") == "policy_error":
        return "__end__"
    return "cost"


def _route_after_cost(state: AetherState) -> Literal["preflight", "__end__"]:
    """Stop the pipeline when the cost gate blocked the deploy."""
    if state.get("current_step") == "cost_error":
        return "__end__"
    return "preflight"


def _route_after_preflight(state: AetherState) -> Literal["build", "__end__"]:
    """Stop when quotas / IAM block the deploy."""
    if state.get("current_step") == "preflight_error":
        return "__end__"
    return "build"


def _route_after_build(state: AetherState) -> Literal["execution", "__end__"]:
    """Halt the pipeline if the image build/push failed; otherwise continue to execution."""
    if state.get("current_step") == "build_error":
        return "__end__"
    return "execution"


def _route_after_plan_approval(state: AetherState) -> Literal["execution", "__end__"]:
    return "execution" if state.get("current_step") == "plan_approved" else "__end__"


def _route_after_execution(state: AetherState) -> Literal["plan_approval", "migration", "__end__"]:
    """After execution, run migrations (when deploy succeeded). Plan/destroy bypass."""
    if state.get("current_step") == "plan_waiting":
        return "__end__" if state.get("plan_only") else "plan_approval"
    action = state.get("requested_action")
    if action in ("plan", "destroy") or state.get("dry_run"):
        return "__end__"
    result = state.get("deployment_result")
    if result is None or not result.success:
        return "__end__"
    return "migration"


def _route_after_migration(state: AetherState) -> Literal["record", "__end__"]:
    return "__end__" if state.get("current_step") == "migrations_error" else "record"


def _route_after_record(state: AetherState) -> Literal["promotion", "__end__"]:
    """Only what was just validated can be promoted: release and hotfix, the mirrors of prod."""
    if state.get("current_step") == "record_error":
        return "__end__"
    envs = state.get("target_environments") or []
    result = state.get("deployment_result")
    if MIRRORS & set(envs) and result and result.success:
        return "promotion"
    return "__end__"


def _route_after_promotion(state: AetherState) -> Literal["credentials", "__end__"]:
    step = state.get("current_step", "")
    if step == "promote_approved":
        return "credentials"
    return "__end__"


def default_checkpoint_path() -> Path:
    """Canonical location for the persistent agent checkpoint database."""
    return Path.home() / ".aetherdeploy" / "agent.sqlite"


def make_sqlite_checkpointer(
    path: Path | str | None = None,
) -> "AsyncCapableSqliteSaver":
    """Return a persistent SQLite-backed checkpoint saver.

    Survives across CLI invocations: HIL interrupts can be resumed days later
    via ``aetherdeploy resume <thread-id>``. See MEJORAS.md §1.2.

    The directory is created on demand. ``check_same_thread=False`` lets the
    same connection be reused across the async tasks LangGraph spawns.
    """
    target = Path(path) if path else default_checkpoint_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    return AsyncCapableSqliteSaver(conn, serde=_SERDE)


def build_graph(checkpointer: "BaseCheckpointSaver | None" = None):
    """Construye y compila el grafo LangGraph de AetherDeploy.

    El flujo es:
      request → discovery → analysis → deployable → proposal → [HIL interrupt] → confirmation
        → credentials → generation → secrets → policy → cost → preflight → build
          → execution → migration
            → record → (si env=release o hotfix y éxito) → [HIL interrupt] → promotion
              → (si aprueba) → credentials → … los mismos pasos, con prod

    En release, hotfix y prod, execution calcula el plan y se detiene en
    plan_approval; si la persona lo aprueba, vuelve y aplica ese mismo plan.

    interrupt_before implementa tres Human-in-the-Loop:
    1. Antes de confirmation: el usuario aprueba la propuesta de arquitectura.
    2. Antes de plan_approval: el usuario aprueba el plan exacto.
    3. Antes de promotion: el usuario decide si promover de release o hotfix a prod.

    Parameters
    ----------
    checkpointer:
        Optional saver to persist agent state. Defaults to an in-memory saver
        (state evaporates when the process exits). Pass the result of
        :func:`make_sqlite_checkpointer` to get a durable SQLite backend that
        allows resuming sessions across CLI invocations (MEJORAS.md §1.2).
    """
    builder = StateGraph(AetherState)

    builder.add_node("request", traced_node(request_node))
    builder.add_node("credentials", traced_node(credentials_node))
    builder.add_node("discovery", traced_node(discovery_node))
    builder.add_node("analysis", traced_node(analysis_node))
    builder.add_node("deployable", traced_node(deployable_node))
    builder.add_node("proposal", traced_node(proposal_node))
    builder.add_node("confirmation", traced_node(confirmation_node))
    builder.add_node("generation", traced_node(generation_node))
    builder.add_node("secrets", traced_node(secrets_node))
    builder.add_node("policy", traced_node(enforced_policy_node))
    builder.add_node("cost", traced_node(cost_node))
    builder.add_node("preflight", traced_node(preflight_node))
    builder.add_node("build", traced_node(build_node))
    builder.add_node("execution", traced_node(execution_node))
    builder.add_node("plan_approval", traced_node(plan_approval_node))
    builder.add_node("migration", traced_node(migration_node))
    builder.add_node("record", traced_node(record_node))
    builder.add_node("promotion", traced_node(promotion_node))

    builder.set_entry_point("request")

    builder.add_conditional_edges(
        "request",
        _route_after_request,
        {"discovery": "discovery", "__end__": END},
    )
    builder.add_conditional_edges(
        "credentials",
        _route_after_credentials,
        {"generation": "generation", "execution": "execution", "__end__": END},
    )

    builder.add_conditional_edges(
        "discovery",
        _route_after_discovery,
        {"analysis": "analysis", "__end__": END},
    )
    builder.add_edge("analysis", "deployable")
    builder.add_conditional_edges(
        "deployable",
        _route_after_deployable,
        {"proposal": "proposal", "__end__": END},
    )
    builder.add_conditional_edges(
        "proposal",
        _route_after_proposal,
        {"confirmation": "confirmation", "__end__": END},
    )

    builder.add_conditional_edges(
        "confirmation",
        _route_after_confirmation,
        {"credentials": "credentials", "proposal": "proposal", "__end__": END},
    )

    builder.add_conditional_edges(
        "generation",
        _route_after_generation,
        {"secrets": "secrets", "__end__": END},
    )
    builder.add_edge("secrets", "policy")
    builder.add_conditional_edges(
        "policy",
        _route_after_policy,
        {"cost": "cost", "execution": "execution", "__end__": END},
    )
    builder.add_conditional_edges(
        "cost",
        _route_after_cost,
        {"preflight": "preflight", "__end__": END},
    )
    builder.add_conditional_edges(
        "preflight",
        _route_after_preflight,
        {"build": "build", "__end__": END},
    )
    builder.add_conditional_edges(
        "build",
        _route_after_build,
        {"execution": "execution", "__end__": END},
    )

    builder.add_conditional_edges(
        "execution",
        _route_after_execution,
        {"plan_approval": "plan_approval", "migration": "migration", "__end__": END},
    )
    builder.add_conditional_edges(
        "plan_approval",
        _route_after_plan_approval,
        {"execution": "execution", "__end__": END},
    )
    builder.add_conditional_edges(
        "migration",
        _route_after_migration,
        {"record": "record", "__end__": END},
    )
    builder.add_conditional_edges(
        "record",
        _route_after_record,
        {"promotion": "promotion", "__end__": END},
    )

    builder.add_conditional_edges(
        "promotion",
        _route_after_promotion,
        {"credentials": "credentials", "__end__": END},
    )

    if checkpointer is None:
        env_path = os.environ.get(_ENV_PERSIST_PATH)
        if env_path:
            checkpointer = make_sqlite_checkpointer(env_path)
    saver = checkpointer if checkpointer is not None else MemorySaver(serde=_SERDE)
    return builder.compile(
        checkpointer=saver,
        interrupt_before=["confirmation", "plan_approval", "promotion"],
    )
