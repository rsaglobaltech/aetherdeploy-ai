"""Terraform policy gate node (MEJORAS.md §3.2).

Runs after generation and before the image build. The placement is deliberate:
catching ``S3 public`` / ``IAM *:*`` / ``0.0.0.0/0`` violations before pushing
a 400 MB image saves time, registry storage, and a chunk of ECR cost.

Hard policy failures end the deploy. In a real environment a rule is only
accepted by an exception written in the repository, with its reason and its
date: ``guards.enforced_policy_node`` passes them. Accepted rules stay in the
report — only the block decision is bypassed.
"""
from __future__ import annotations

import os
from pathlib import Path

from ...policy import PolicyResult, run_policy_gate
from ...policy.exceptions import HOW
from ...projects import terraform_folder
from ..context import _emitter_var
from ..state import AetherState


SKIP_ENVS: frozenset[str] = frozenset({"local"})


def _is_disabled() -> bool:
    return os.environ.get("AETHER_POLICY_DISABLED") == "1"


def _allowlist_from_env() -> list[str]:
    raw = os.environ.get("AETHER_ALLOW_POLICY", "")
    return [item.strip() for item in raw.split(",") if item.strip()]


def _envs_to_check(state: AetherState) -> list[str]:
    envs = state.get("target_environments") or []
    return [env for env in envs if env not in SKIP_ENVS]


def _format_blockers(result: PolicyResult, limit: int = 10) -> str:
    lines: list[str] = []
    for finding in result.blocked_by[:limit]:
        loc = f"{finding.file}"
        if finding.line is not None:
            loc = f"{loc}:{finding.line}"
        lines.append(
            f"  ✗ {finding.severity.upper()} {finding.rule_id} [{finding.tool}] "
            f"{finding.resource} ({loc}) — {finding.message}"
        )
    extra = len(result.blocked_by) - limit
    if extra > 0:
        lines.append(f"  … and {extra} more")
    return "\n".join(lines)


async def policy_node(state: AetherState, accepted: list[str] | None = None) -> dict:
    """Runs Checkov + tfsec on every generated Terraform directory; ``accepted`` rules do not block."""
    emit = _emitter_var.get()

    if _is_disabled():
        emit({"type": "message", "role": "assistant", "content": "Skipping policy gate (AETHER_POLICY_DISABLED=1)."})
        return {"current_step": "policy_skipped"}

    if state.get("dry_run"):
        return {"current_step": "policy_skipped"}

    project_path = Path(state.get("project_path") or ".")
    envs = _envs_to_check(state)
    if not envs:
        return {"current_step": "policy_skipped"}

    allowlist = _allowlist_from_env() if accepted is None else accepted
    aggregate: dict[str, dict] = {}
    blocking_envs: list[str] = []
    blocking_rules: set[str] = set()
    new_messages: list[dict] = list(state.get("messages", []))

    emit({"type": "progress", "step": "policy_start", "percentage": 64})

    for env in envs:
        tf_dir = terraform_folder(project_path, env)
        if not tf_dir.exists():
            aggregate[env] = {"skipped": True, "reason": "no terraform directory"}
            continue

        emit({
            "type": "message",
            "role": "assistant",
            "content": f"Running policy gate on .aetherdeploy/terraform/{env} ...",
        })
        result = run_policy_gate(tf_dir, allowlist=allowlist)
        aggregate[env] = _result_to_dict(result)

        emit({"type": "message", "role": "assistant", "content": result.summary()})
        if result.overrides_applied:
            emit({
                "type": "message",
                "role": "assistant",
                "content": f"Allow-list applied to: {', '.join(sorted(set(result.overrides_applied)))}",
            })
        if result.blocked:
            emit({"type": "message", "role": "assistant", "content": _format_blockers(result)})
            blocking_envs.append(env)
            blocking_rules.update(f.rule_id for f in result.blocked_by)
        new_messages.append({"role": "assistant", "content": f"[{env}] {result.summary()}"})

    if blocking_envs:
        emit({"type": "progress", "step": "policy_blocked", "percentage": 100})
        return {
            "current_step": "policy_error",
            "policy_results": aggregate,
            "errors": [
                *state.get("errors", []),
                f"Policy gate blocked: {', '.join(blocking_envs)} ({', '.join(sorted(blocking_rules))}). {HOW}",
            ],
            "messages": new_messages,
        }

    emit({"type": "progress", "step": "policy_done", "percentage": 66})
    return {
        "current_step": "policy_done",
        "policy_results": aggregate,
        "messages": new_messages,
    }


def _result_to_dict(result: PolicyResult) -> dict:
    return {
        "blocked": result.blocked,
        "summary": result.summary(),
        "tools_run": result.report.tools_run,
        "tools_skipped": result.report.tools_skipped,
        "failures": result.report.raw_failures,
        "overrides_applied": result.overrides_applied,
        "findings": [f.to_dict() for f in result.report.findings],
        "blocked_by": [f.to_dict() for f in result.blocked_by],
    }
