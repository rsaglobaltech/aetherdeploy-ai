"""Checks every deployment passes, whatever channel asked for it.

They live in the graph, not in the CLI, the conversation or the SDK, so no
channel can reach Terraform without them.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

from ...analyzers.deployable import why_not_deployable
from ...environments import (
    REAL_ENVIRONMENTS,
    InvalidTargetError,
    validate_environments,
    validate_provider,
)
from ...policy import exceptions
from ...providers.aws.releases import releases_of
from ...secrets.external import why_nobody_is_told, why_not_supplied
from ...terraform.state_backend import why_not_this_account
from ...versions import why_not_from_here, why_not_this_version
from ..context import _emitter_var
from ..state import AetherState
from .execution import check_prod_credentials
from .policy import policy_node

# Findings no allow-list can accept in a real environment.
_ALWAYS_BLOCKING_RULES: frozenset[str] = frozenset({"CKV_AWS_260"})
_NOT_INSTALLED = "binary not found on PATH"


def _action(state: AetherState) -> str:
    return state.get("requested_action") or "deploy"


def _real_environments(state: AetherState) -> list[str]:
    return [env for env in state.get("target_environments") or [] if env in REAL_ENVIRONMENTS]


def _stop(state: AetherState, step: str, error: str) -> dict:
    return {
        "current_step": step,
        "errors": [*state.get("errors", []), error],
        "messages": [*state.get("messages", []), {"role": "assistant", "content": error}],
    }


def _version_problem(state: AetherState) -> str | None:
    """Why a real environment cannot receive the branch or tag of the project."""
    if _action(state) != "deploy" or state.get("dry_run"):
        return None  # nothing changes
    path = Path(state.get("project_path") or ".")
    return next(filter(None, (why_not_from_here(path, env) for env in _real_environments(state))), None)


def _versions(state: AetherState) -> tuple[dict, str | None]:
    """The version each environment is going to receive, or why one cannot."""
    path = Path(state.get("project_path") or ".")
    region = getattr(state.get("architecture_proposal"), "region", None) or "us-east-1"
    versions: dict = {}
    for env in _real_environments(state):
        if env not in ("release", "hotfix", "prod"):
            continue
        try:
            version, problem = why_not_this_version(path, env, releases_of(path, region))
        except Exception as exc:  # noqa: BLE001 — not knowing is not a permission
            problem = f"Could not read which versions are validated: {exc}"
        if problem:
            return {}, problem
        versions[env] = version
    return versions, None


async def request_node(state: AetherState) -> dict:
    """Rejects an unknown target before anything is analysed or generated."""
    action = _action(state)
    try:
        if action != "analyze":
            validate_provider(state.get("preferred_provider"))
        if action not in ("analyze", "init") or state.get("target_environments"):
            validate_environments(state.get("target_environments"))
    except InvalidTargetError as exc:
        return _stop(state, "request_rejected", str(exc))
    return {"current_step": "request_accepted"}


async def deployable_node(state: AetherState) -> dict:
    """Stops before proposing what a real environment could not run."""
    problem = _version_problem(state)
    if problem:
        return _stop(state, "not_deployable_error", problem)
    topology = state.get("application_topology")
    if topology is None or not _real_environments(state) or _action(state) not in ("deploy", "plan"):
        return {"current_step": state.get("current_step", "")}
    deploying = _action(state) == "deploy" and not state.get("dry_run") and not state.get("approved_plans")
    reason = why_not_deployable(Path(state.get("project_path") or "."), topology, deploying=deploying)
    if reason:
        return _stop(state, "not_deployable_error", reason)
    return {"current_step": "deployable"}


async def credentials_node(state: AetherState) -> dict:
    """Stops a real deployment without its version or its credentials, before generating."""
    problem = _version_problem(state)  # again: a promotion changes the environment
    if problem:
        return _stop(state, "credentials_error", problem)
    if _action(state) == "deploy" and not state.get("dry_run") and _real_environments(state):
        missing = check_prod_credentials(state.get("preferred_provider") or "aws")
        if missing:
            return _stop(state, "credentials_error", missing["message"])
        for env in _real_environments(state):
            problem = await asyncio.to_thread(why_not_this_account, Path(state.get("project_path") or "."), env)
            if problem:
                return _stop(state, "credentials_error", problem)
        versions, problem = await asyncio.to_thread(_versions, state)
        if problem:
            return _stop(state, "credentials_error", problem)
        project, proposal = Path(state.get("project_path") or "."), state.get("architecture_proposal")
        for env in _real_environments(state):
            problem = why_nobody_is_told(env) if not state.get("approved_plans") else None  # an approved plan has it
            if problem:
                return _stop(state, "credentials_error", problem)
        for env in versions:
            problem = why_not_supplied(project, proposal, env)
            if problem:
                return _stop(state, "credentials_error", problem)
        return {"current_step": "credentials_ready", "versions": versions}
    return {"current_step": "credentials_ready"}


async def enforced_policy_node(state: AetherState) -> dict:
    """Runs the policy gate and refuses a real deployment it did not really check."""
    accepted = exceptions.load(Path(state.get("project_path") or "."))
    deploying = _action(state) == "deploy" and not state.get("dry_run") and _real_environments(state)
    if deploying and accepted.problem:
        return _stop(state, "policy_error", accepted.problem)
    result = await policy_node(state, accepted=[one.rule for one in accepted.valid.values()])
    for checked in result.get("policy_results", {}).values():
        used = {rule.upper() for rule in checked.get("overrides_applied", [])}
        checked["exceptions"] = [one.to_dict() for rule, one in accepted.valid.items() if rule in used]
    if _action(state) != "deploy":
        # A plan applies nothing: findings are shown and the plan goes on.
        return {**result, "current_step": "policy_reported", "errors": state.get("errors", [])}
    if state.get("dry_run"):
        return result

    problems = []
    for env in _real_environments(state):
        problem = _unchecked(result.get("policy_results", {}).get(env))
        if problem:
            problems.append(f"{env}: {problem}")
    if not problems:
        return _explain(result, accepted, state)

    # Built from the incoming errors: the gate's own hint suggests an
    # allow-list, which does not help here.
    error = f"Policy gate blocked the deployment. {' '.join(problems)}"
    _emitter_var.get()({"type": "progress", "step": "policy_blocked", "percentage": 100})
    messages = result.get("messages", state.get("messages", []))
    return {**_stop({**state, "errors": state.get("errors", []), "messages": messages}, "policy_error", error), "policy_results": result.get("policy_results", {})}


def _explain(result: dict, accepted: exceptions.Exceptions, state: AetherState) -> dict:
    """Says why something that used to be accepted blocks now."""
    if result.get("current_step") != "policy_error":
        return result
    blocking = {finding["rule_id"] for its in result.get("policy_results", {}).values() for finding in its.get("blocked_by", [])}
    why = [f"The exception for {one.rule} expired on {one.until}." for rule, one in accepted.expired.items() if rule in {b.upper() for b in blocking}]
    if os.environ.get("AETHER_ALLOW_POLICY"):
        why.append("AETHER_ALLOW_POLICY is not accepted in a real environment.")
    if not why:
        return result
    return {**result, "errors": [*result["errors"][:-1], f"{result['errors'][-1]} {' '.join(why)}"]}


def _unchecked(result: dict | None) -> str | None:
    """Says why a policy result does not prove the environment was checked."""
    if not result or result.get("skipped"):
        if os.environ.get("AETHER_POLICY_DISABLED") == "1":
            return "AETHER_POLICY_DISABLED is not accepted in a real environment; Checkov must run."
        return "No scanner checked the infrastructure. Install Checkov: pip install checkov."
    failures = list(result.get("failures", []))
    failures += [f"{tool}: {why}" for tool, why in result["tools_skipped"].items() if why != _NOT_INSTALLED]
    if failures:
        return f"A scanner failed: {'; '.join(failures)}."
    if not result["tools_run"]:
        return "No scanner is installed. Install Checkov: pip install checkov."
    found = sorted({f["rule_id"] for f in result["findings"]} & _ALWAYS_BLOCKING_RULES)
    if found:
        return f"{', '.join(found)} cannot be allowed in a real environment."
    return None
