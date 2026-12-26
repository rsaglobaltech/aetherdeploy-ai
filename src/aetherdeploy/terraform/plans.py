"""Plans a person approves: kept exactly as they read them, applied as they are.

The name of a plan is the SHA-256 of everything needed to apply it. Approving
the name approves the content: whatever is changed later has another name.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import time
import zipfile
from pathlib import Path
from typing import Any

PLAN_FILE = "tfplan"
MAX_AGE_HOURS = 24
_ABOUT = "about.json"
_AGAIN = "Nothing was changed. Calculate another plan."


class PlanError(RuntimeError):
    """A plan that must not be applied, said for the person."""


def save(store: Any, tf_dir: Path, about: dict) -> str:
    """Keeps the plan calculated in ``tf_dir`` and returns its name."""
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w", zipfile.ZIP_DEFLATED) as package:
        for path in sorted(tf_dir.iterdir()):
            if path.is_file() and not path.name.startswith("terraform.tfstate"):
                package.writestr(path.name, path.read_bytes())
        package.writestr(_ABOUT, json.dumps({**about, "calculated": time.time()}))
    name = hashlib.sha256(content.getvalue()).hexdigest()
    store.write(_key(about["environment"], name), content.getvalue())
    (tf_dir / PLAN_FILE).unlink(missing_ok=True)  # it may hold secrets
    return name


def restore(store: Any, name: str, env: str, version: Any, tf_dir: Path) -> dict:
    """Leaves an approved plan ready to apply and returns what it is about."""
    if not re.fullmatch(r"[0-9a-f]{64}", name):
        raise PlanError(f"'{name}' is not the name of a plan. {_AGAIN}")
    content = store.read(_key(env, name))
    if content is None:
        raise PlanError(f"There is no plan {name[:12]} for {env}. {_AGAIN}")
    if hashlib.sha256(content).hexdigest() != name:
        raise PlanError(f"The stored plan does not match the approved one, {name[:12]}: somebody modified it. {_AGAIN}")
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        about = json.loads(package.read(_ABOUT))
        if time.time() - about["calculated"] > MAX_AGE_HOURS * 3600:
            raise PlanError(f"The plan {name[:12]} is more than {MAX_AGE_HOURS} hours old. {_AGAIN}")
        if (about["version"], about["tree"]) != (version.number, version.tree):
            raise PlanError(f"The plan {name[:12]} is of v{about['version']} (commit {about['commit'][:7]}), "
                            f"and the code here is v{version.number} (commit {version.commit[:7]}). {_AGAIN}")
        tf_dir.mkdir(parents=True, exist_ok=True)
        package.extractall(tf_dir, [n for n in package.namelist() if n != _ABOUT])
    return about


def _key(env: str, name: str) -> str:
    return f"plans/{env}/{name}.zip"


def is_stale(terraform_output: str) -> bool:
    """Terraform refuses a plan when the state changed after calculating it."""
    return "Saved plan is stale" in terraform_output


def changes(shown: str) -> dict[str, list[str]]:
    """What a plan does, by address. Only addresses: the values may be secrets."""
    done: dict[str, list[str]] = {"create": [], "change": [], "replace": [], "destroy": []}
    for resource in json.loads(shown).get("resource_changes") or []:
        actions = resource["change"]["actions"]
        kind = {("create",): "create", ("update",): "change", ("delete",): "destroy"}.get(
            tuple(actions), "replace" if "delete" in actions else None)
        if kind:
            done[kind].append(resource["address"])
    return done


def summary(env: str, version: Any, done: dict[str, list[str]], cost: str, risks: list[str] | None = None) -> str:
    counts = ", ".join(f"{kind} {len(done[kind])}" for kind in done)
    lines = [f"Plan for {env}: v{version.number} (commit {version.commit[:7]})", f"{counts}. Cost: {cost}", *(risks or [])]
    for kind in ("destroy", "replace", "change", "create"):  # what can hurt, first
        lines += [f"  {kind}: {address}" for address in done[kind]]
    return "\n".join(lines)
