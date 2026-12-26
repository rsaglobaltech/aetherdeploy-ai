from __future__ import annotations

import asyncio
from pathlib import Path

from ...analyzers.health_path import find_health_path
from ...config import get_config
from ...docker.composer import app_port
from ...environments import MIRRORS, validate_environments
from ...github.permissions import boundary_arn
from ...projects import account_for, environment_label, own_folder, project_slug, resource_project, terraform_folder
from ...providers import get_provider
from ...providers.aws import mirror
from ...secrets.external import external_keys, value_for
from ...terraform.generator import AppRuntime, TerraformGenerator, missing_services
from ...terraform.state_backend import backend_file, ensure_state_backend, prepare_state, why_not_this_account
from ..context import _emitter_var
from ..state import AetherState

_generator = TerraformGenerator()


def runtime_of(analysis, project_path: Path) -> AppRuntime:
    """The port and the health check of this project, not of a typical one."""
    if analysis is None:
        return AppRuntime()
    return AppRuntime(port=app_port(analysis), health_path=find_health_path(project_path, analysis) or "/")


async def generation_node(state: AetherState) -> dict:
    """Genera los ficheros Terraform y los escribe en .aetherdeploy/terraform/."""
    emit = _emitter_var.get()
    project_path = state.get("project_path") or "."
    proposal = state.get("architecture_proposal")
    dry_run = state.get("dry_run", False)
    envs = validate_environments(state.get("target_environments"))

    if proposal is None:
        return {
            "current_step": "generation_error",
            "errors": [*state.get("errors", []), "No architecture proposal available"],
        }

    emit({"type": "progress", "step": "generation_start", "percentage": 60})
    emit({"type": "message", "role": "assistant", "content": "Generating infrastructure as code..."})
    folder = Path(project_path)
    app = runtime_of(state.get("project_analysis"), folder)
    all_configs: dict[str, str] = {}
    use_remote_backend = get_config().state_backend == "remote"

    notes: list[str] = []

    def stop(error: str) -> dict:
        emit({"type": "message", "role": "assistant", "content": error})
        return {"current_step": "generation_error", "errors": [*state.get("errors", []), error]}

    for env in envs:
        provider = get_provider(proposal.provider)
        label = environment_label(folder, env)
        # Local keeps its state here: AWS Emulator forgets everything when it
        # stops. Other envs can opt out of the remote backend explicitly via
        # AETHER_STATE_BACKEND=local.
        remote = env != "local" and use_remote_backend
        backend = provider.get_terraform_backend_config(label, project_slug(folder)) if remote else None

        # A plan and an init also prepare the store, so they need the right account too.
        problem = await asyncio.to_thread(why_not_this_account, folder, env) if remote and not dry_run else None
        if problem:
            return stop(problem)
        try:
            account = account_for(folder, env) if env != "local" else None
        except ValueError as exc:
            return stop(str(exc))
        limit = boundary_arn(project_slug(folder), env, account) if account else None

        copy_of = None
        if env in MIRRORS and not dry_run and state.get("requested_action") == "deploy":
            try:
                copy_of, told = await asyncio.to_thread(_data_of_prod, folder, env, proposal)
            except Exception as exc:  # noqa: BLE001 — not knowing whether there is data is not "there is none"
                return stop(f"Could not check whether prod has data to copy: {exc}")
            if told:
                emit({"type": "message", "role": "assistant", "content": told})
                notes.append(told)

        # Without a value the application would not start: those stay out, and secrets_node says so.
        keys = [key for key in external_keys(folder, proposal) if value_for(key.name, env)] if env != "local" else []
        configs = _generator.generate(proposal, resource_project(folder, label), environment=env,
                                      backend_config=backend, app=app, label=label, app_secrets=keys, copy_of=copy_of,
                                      permissions_boundary=limit)
        missing = missing_services(proposal, configs["main.tf"], env) if proposal.provider == "aws" else []
        if missing:
            return stop(f"The template does not create what was proposed: {', '.join(missing)}. Nothing was generated.")
        all_configs.update({f"{label}/{k}": v for k, v in configs.items()})
        if dry_run:
            continue

        own_folder(folder)
        output_dir = terraform_folder(folder, env)
        _generator.write(configs, output_dir)
        if remote:
            emit({"type": "message", "role": "assistant", "content": f"Preparing the store for the state of '{env}'..."})
            ready, problem = await asyncio.to_thread(
                prepare_state, provider, project_slug(folder), env, label, ensure_state_backend)
            if problem:
                return stop(problem)
            _generator.write({"backend.hcl": backend_file(ready)}, output_dir)

    action = "generated (dry-run)" if dry_run else "written to `.aetherdeploy/terraform/`"

    return {
        "terraform_configs": all_configs,
        "current_step": "generation_done",
        "notes": notes,
        "messages": [
            *state.get("messages", []),
            {
                "role": "assistant",
                "content": (
                    f"Terraform files {action}: "
                    f"{', '.join(configs.keys())} for {', '.join(envs)}"
                ),
            },
        ],
    }


def _data_of_prod(project_path: Path, env: str, proposal) -> tuple[str | None, str | None]:
    """The database a mirror copies, if prod has one, and what to tell the person."""
    if not any(service.purpose == "database" for service in proposal.services):
        return None, None
    prod, here = (f"{resource_project(project_path, name)}-{name}" for name in ("prod", env))
    if mirror.database_exists(here, proposal.region):
        copy = prod if mirror.database_exists(prod, proposal.region) else None
        return copy, f"{env} keeps the data it was created with. For a new copy of prod, destroy {env} first."
    if mirror.database_exists(prod, proposal.region):
        return prod, f"The database of {env} is a temporary copy of the one in prod, with real data. Destroying {env} deletes it."
    return None, f"prod has no database yet: the one of {env} is created empty."
