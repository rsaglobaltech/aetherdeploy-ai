"""The result of a run without a person in front, for another program to read."""
from __future__ import annotations

import json
from pathlib import Path

from .agent.nodes.execution import _redact_secrets, risks_of
from .environments import REAL_ENVIRONMENTS
from .versions import GitError, current_branch, git, version_of


def result_of(state: dict) -> dict:
    """What each environment ended with. Never includes a secret."""
    outcome = state.get("deployment_result")
    done = outcome.environments if outcome else {}
    project, plans = Path(state.get("project_path") or "."), state.get("plans") or {}
    planned = state.get("current_step") == "plan_waiting"
    risks = {env: risks_of(state, env) for env in state.get("target_environments") or []}
    environments = [
        {
            "environment": env,
            "success": bool(done.get(env, {}).get("success")) and not state.get("errors"),
            "deployed": bool(done.get(env, {}).get("success")) and not (planned and env in plans),
            "address": next(iter(done.get(env, {}).get("endpoints") or []), None),
            "dashboard": done.get(env, {}).get("dashboard"),
            "image": done.get(env, {}).get("running_image"),
            "plan": plans.get(env, {}).get("id"),
            "summary": plans.get(env, {}).get("summary"),
            "exceptions": risks[env]["exceptions"],
            "pending_vulnerabilities": risks[env]["pending_vulnerabilities"],
            **_version(project, env, (state.get("versions") or {}).get(env)),
        }
        for env in state.get("target_environments") or []
    ]
    success = bool(environments) and all(e["success"] for e in environments)
    return _clean({"success": success, "environments": environments,
                   "notes": state.get("notes") or [], "errors": state.get("errors") or []})


def refused(message: str) -> dict:
    return _clean({"success": False, "environments": [], "notes": [], "errors": [message]})


def write(result: dict, file: Path | None) -> None:
    """One line at the end of the output, and the same in ``file``."""
    line = json.dumps(result, ensure_ascii=True)
    if file:
        file.write_text(line + "\n", encoding="utf-8")
    print(line, flush=True)


def _version(project: Path, env: str, version) -> dict:
    if version:
        return {"version": version.number, "commit": version.commit}
    if env not in REAL_ENVIRONMENTS:
        return {"version": None, "commit": None}
    try:
        commit = git(project, "rev-parse", "HEAD")
        return {"version": version_of(current_branch(project) or "") or commit[:12], "commit": commit}
    except GitError:
        return {"version": None, "commit": None}


def _clean(value):
    if isinstance(value, str):
        return _redact_secrets(value)
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    return [_clean(item) for item in value] if isinstance(value, list) else value
