from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path

import yaml

from ...docker.builder import detect_dockerfile
from ...docker.composer import (
    GENERATED_DOCKERFILE,
    GENERATED_DOCKERIGNORE,
    DockerComposer,
    app_port,
)
from ...docker.runner import DockerRunner
from ...emulator import EmulatorError, project_id
from ...emulator import runner as emulator_runner
from ...environments import MIRRORS, validate_environments
from ...models import PROFILE_NANO, DeploymentResult
from ...config import get_config
from ...projects import environment_label, own_folder, project_slug, resource_project, terraform_folder
from ...providers.aws import mirror, running, site
from ...providers.aws.releases import releases_of
from ...secrets.external import redact, supplied
from ...terraform import plans
from ...terraform.generator import TerraformGenerator
from ...terraform.runner import TerraformRunner
from ...terraform.state_backend import backend_file, prepare_state, why_not_this_account
from ...versions import WORKING_BRANCH, version_of
from ..context import _emitter_var  # noqa: F401 — re-exported for backward compat
from ..state import AetherState
from .health import check_endpoints

_composer = DockerComposer()
_docker = DockerRunner()
_terraform = TerraformRunner()

# Patterns that indicate the Terraform provider could not authenticate.
# These errors do not mean the IaC is wrong — just that credentials are missing.
_CRED_ERROR_RE = re.compile(
    r"No valid credential sources found"
    r"|failed to refresh cached credentials"
    r"|NoCredentialProviders"
    r"|InvalidClientTokenId"
    r"|credential.source",
    re.IGNORECASE,
)


def _is_credential_error(error: str) -> bool:
    return bool(_CRED_ERROR_RE.search(error))


# ---------------------------------------------------------------------------
# Comprobaciones de credenciales
# ---------------------------------------------------------------------------

def check_prod_credentials(provider: str) -> dict | None:
    """Returns a dict with missing credential fields for the given provider, or None if OK."""
    provider = provider.lower()

    if provider == "aws":
        has_env = os.environ.get("AWS_ACCESS_KEY_ID") and os.environ.get("AWS_SECRET_ACCESS_KEY")
        has_file = Path(os.path.expanduser("~/.aws/credentials")).exists()
        if not has_env and not has_file:
            return {
                "provider": "aws",
                "message": (
                    "No AWS credentials found. "
                    "Provide AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY."
                ),
                "fields": ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"],
            }

    elif provider == "gcp":
        has_env = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        has_file = Path(os.path.expanduser(
            "~/.config/gcloud/application_default_credentials.json"
        )).exists()
        if not has_env and not has_file:
            return {
                "provider": "gcp",
                "message": (
                    "No GCP credentials found. "
                    "Provide the path to your service account JSON file."
                ),
                "fields": ["GOOGLE_APPLICATION_CREDENTIALS"],
            }

    elif provider == "azure":
        has_env = (
            os.environ.get("AZURE_CLIENT_ID")
            and os.environ.get("AZURE_CLIENT_SECRET")
            and os.environ.get("AZURE_TENANT_ID")
        )
        az_token = Path(os.path.expanduser("~/.azure/msal_token_cache.json")).exists()
        if not has_env and not az_token:
            return {
                "provider": "azure",
                "message": (
                    "No Azure credentials found. "
                    "Provide AZURE_CLIENT_ID, AZURE_CLIENT_SECRET, and AZURE_TENANT_ID."
                ),
                "fields": ["AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET", "AZURE_TENANT_ID"],
            }

    return None


async def execution_node(state: AetherState) -> dict:
    """Executes the requested action, routing by environment: this machine or AWS."""
    emit = _emitter_var.get()
    envs = validate_environments(state.get("target_environments"))
    dry_run = state.get("dry_run", False)
    requested_action = state.get("requested_action") or "deploy"
    project_path = Path(state.get("project_path") or ".")
    analysis = state.get("project_analysis")
    proposal = state.get("architecture_proposal")

    if requested_action == "plan":
        return await _plan_environments(project_path, proposal, envs, state)

    if requested_action == "destroy":
        return await _destroy_environments(project_path, envs, state)

    if dry_run:
        return {
            "deployment_result": DeploymentResult(success=True, endpoints=["(dry-run)"]),
            "current_step": "deployed",
            "messages": [
                *state.get("messages", []),
                {"role": "assistant", "content": "Dry-run complete. No real deployment was executed."},
            ],
        }

    env_results: dict = {}
    all_endpoints: list[str] = []
    errors: list[str] = []
    versions, approved = state.get("versions") or {}, state.get("approved_plans") or {}
    before = state.get("deployment_result") if approved else None
    to_approve: dict[str, dict] = {}

    for env in envs:
        version = versions.get(env)
        if approved and env not in approved and before and env in before.environments:
            result = before.environments[env]  # it was deployed while the plan of another was calculated
        elif env == "local":
            result = await _deploy_local(project_path, analysis, proposal)
        elif version and env not in approved:
            with supplied(project_path, proposal, env):
                result = await _calculate_plan(project_path, proposal, env, version, state)
            if result.get("success"):
                to_approve[env] = result["plan"]
        else:
            with supplied(project_path, proposal, env):
                result = await _deploy_prod(project_path, analysis, proposal, env, version, approved.get(env))

        env_results[env] = result
        all_endpoints.extend(result.get("endpoints", []))
        if not result.get("success"):
            errors.append(f"{env}: {result.get('error', 'unknown failure')}")

    success = len(errors) == 0
    if success and to_approve:
        told = "\n\n".join(f"{plan['summary']}\nPlan {plan['id']}, valid for 24 hours." for plan in to_approve.values())
        return {
            "deployment_result": DeploymentResult(environments=env_results, endpoints=all_endpoints, success=False),
            "plans": to_approve,
            "current_step": "plan_waiting",
            "messages": [*state.get("messages", []), {"role": "assistant", "content": told}],
        }
    endpoint_str = ", ".join(all_endpoints) if all_endpoints else "(none)"

    return {
        "deployment_result": DeploymentResult(
            environments=env_results,
            endpoints=all_endpoints,
            success=success,
        ),
        "current_step": "deployed" if success else "deploy_error",
        "errors": [*state.get("errors", []), *errors],
        "messages": [
            *state.get("messages", []),
            {
                "role": "assistant",
                "content": (
                    f"{'✓ Deployment complete' if success else '✗ Deployment finished with errors'}. "
                    f"Endpoints: {endpoint_str}"
                ),
            },
        ],
    }


async def _plan_environments(project_path: Path, proposal, envs: list[str], state: AetherState) -> dict:
    """Runs terraform init/plan per environment and returns a preview without applying changes."""
    env_results: dict = {}
    errors: list[str] = []

    for env in envs:
        if env == "local":
            result = {
                "success": True,
                "preview": "Local runs in Docker and AWS Emulator, which starts empty: everything would be created.",
            }
        else:
            result = await _terraform_plan_env(project_path, proposal, env)

        env_results[env] = result
        if not result.get("success"):
            errors.append(f"{env}: {result.get('error', 'unknown failure')}")

    success = len(errors) == 0

    # If every failure is a credential error, the IaC is correct but cloud auth is missing.
    # Report as a soft success: Terraform config is ready, credentials needed for the live diff.
    if not success and all(
        env_results.get(env, {}).get("credential_error")
        for env in env_results
        if not env_results[env].get("success")
    ):
        emit = _emitter_var.get()
        emit({"type": "progress", "step": "plan_cred_missing", "percentage": 100})
        return {
            "deployment_result": DeploymentResult(
                environments=env_results,
                endpoints=[],
                success=False,
            ),
            "current_step": "plan_ready",
            "errors": state.get("errors", []),
            "messages": [
                *state.get("messages", []),
                {
                    "role": "assistant",
                    "content": (
                        "✓ Terraform configuration generated at `.aetherdeploy/terraform/`.\n"
                        "Terraform plan requires cloud credentials to calculate the live diff. "
                        "Configure your credentials and run /plan again for the full diff, "
                        "or run /deploy to apply the configuration directly."
                    ),
                },
            ],
        }

    return {
        "deployment_result": DeploymentResult(
            environments=env_results,
            endpoints=["(plan: no changes applied)"] if success else [],
            success=success,
        ),
        "current_step": "plan_ready" if success else "deploy_error",
        "errors": [*state.get("errors", []), *errors],
        "messages": [
            *state.get("messages", []),
            {
                "role": "assistant",
                "content": (
                    "Plan complete. No infrastructure was applied; review the summary above before running /deploy."
                    if success
                    else "The plan encountered errors. No infrastructure was applied."
                ),
            },
        ],
    }


async def _destroy_environments(project_path: Path, envs: list[str], state: AetherState) -> dict:
    """Destroys each environment whose exact name a person typed to confirm it.

    This is the only way to destroy anything: the conversation, the CLI and the
    SDK all call it. ``state["destroy_confirmations"]`` maps each environment to
    the text typed for it; anything but the same name leaves it untouched. The
    one exception is ``state["closed_branch"]``, the branch of a closed pull
    request, which only reaches the feature environment of that branch.
    """
    confirmations = state.get("destroy_confirmations") or {}
    closed = state.get("closed_branch")
    env_results: dict = {}
    errors: list[str] = []

    for env in validate_environments(envs):
        if closed is not None:
            if env != "feature" or not re.fullmatch(WORKING_BRANCH, closed):
                result = {"success": False, "error": "a closed pull request only destroys the feature environment "
                                                     "of its branch feature/xxx or bugfix/xxx; nothing was destroyed"}
            else:
                result = await _destroy_terraform_env(project_path, env, closed)
        elif confirmations.get(env) != env:
            result = {"success": False, "error": "not confirmed; nothing was destroyed"}
        elif env == "local":
            result = await _destroy_local(project_path)
        elif env == "integration" and (branch := state.get("destroy_branch")):
            if branch.startswith("release/") and version_of(branch):
                result = await _destroy_terraform_env(project_path, env, branch)
            else:
                result = {"success": False, "error": f"'{branch}' is not a branch release/X.Y.Z; nothing was destroyed"}
        else:
            result = await _destroy_terraform_env(project_path, env)

        env_results[env] = result
        if not result.get("success"):
            errors.append(f"{env}: {result.get('error', 'unknown failure')}")

    success = len(errors) == 0
    return {
        "deployment_result": DeploymentResult(
            environments=env_results,
            endpoints=[],
            success=success,
        ),
        "current_step": "destroyed" if success else "deploy_error",
        "errors": [*state.get("errors", []), *errors],
        "messages": [
            *state.get("messages", []),
            {
                "role": "assistant",
                "content": (
                    "✓ All resources destroyed successfully."
                    if success
                    else "✗ Destroy finished with errors. Some resources may still exist."
                ),
            },
        ],
    }


async def _destroy_local(project_path: Path) -> dict:
    """Removes this project's containers; its emulated infrastructure goes with them."""
    emit = _emitter_var.get()
    emit({"type": "progress", "step": "docker_down", "percentage": 50})
    project_path = project_path.resolve()

    compose_file = _own_compose_file(project_path)
    if compose_file is None:
        emit({
            "type": "message",
            "role": "assistant",
            "content": "This project has nothing deployed locally; nothing to stop.",
        })
    else:
        emit({"type": "message", "role": "assistant", "content": "Removing the local containers and their emulated infrastructure..."})
        result = await asyncio.to_thread(_docker.down, compose_file)
        if not result.ok:
            return {"success": False, "error": f"docker compose down failed: {_redact_secrets(result.stderr)}"}
        _forget_local_state(project_path)
        emit({"type": "message", "role": "assistant", "content": "The local database keeps its data in its Docker volume."})

    emit({"type": "progress", "step": "docker_down_done", "percentage": 100})
    return {"success": True}


def _own_compose_file(project_path: Path) -> Path | None:
    """The project's compose file, unless it names the containers of another
    folder (a copied project) or predates per-project names."""
    compose_file = project_path / ".aetherdeploy" / "docker-compose.yml"
    try:
        name = (yaml.safe_load(compose_file.read_text(encoding="utf-8")) or {}).get("name")
    except (OSError, yaml.YAMLError, AttributeError):
        return None
    return compose_file if name == project_id(project_path) else None


def _forget_local_state(project_path: Path) -> None:
    """The emulator keeps nothing after it stops, so its files and state are stale."""
    emulator_runner.forget(project_path)
    for name in ("terraform.tfstate", "terraform.tfstate.backup"):
        (project_path / ".aetherdeploy" / "terraform" / "local" / name).unlink(missing_ok=True)


async def _destroy_terraform_env(project_path: Path, env: str, branch: str | None = None) -> dict:
    """Runs terraform destroy for a cloud environment."""
    emit = _emitter_var.get()
    problem = await asyncio.to_thread(why_not_this_account, project_path, env)
    if problem:
        return {"success": False, "error": problem}
    tf_dir = terraform_folder(project_path, env, branch)
    if env == "integration" and tf_dir.name == env and not tf_dir.exists():
        return {"success": False, "error": "each release has its own integration: say which one with "
                                           "--branch release/X.Y.Z; nothing was destroyed"}

    from_state = not tf_dir.exists() and bool(branch or get_config().state_backend == "remote")
    if from_state:
        problem = await asyncio.to_thread(_write_for_destroy, project_path, env, branch, tf_dir)
        if problem:
            return {"success": False, "error": problem}
    if not tf_dir.exists():
        return {"success": False, "error": f"No Terraform found at {tf_dir}; nothing was destroyed"}

    if not _terraform.is_available():
        return {"success": False, "error": "terraform CLI is not available"}

    def _fwd(line: str) -> None:
        if line.strip():
            emit({"type": "message", "role": "assistant", "content": _redact_secrets(line)})

    emit({"type": "progress", "step": f"{env}_tf_init", "percentage": 30})
    emit({"type": "message", "role": "assistant", "content": f"Initializing Terraform for '{env}' (read-only state)..."})
    init = await _terraform.init_streaming(tf_dir, on_line=_fwd)
    if not init.ok:
        return {"success": False, "error": _extract_tf_error(init.stderr or init.stdout)}

    if from_state and env != "feature":
        problem = await asyncio.to_thread(_remove_protection_in_aws, project_path, env, branch, tf_dir)
    else:
        problem = await _remove_protection(tf_dir, env, _fwd)
    if problem:
        return {"success": False, "error": problem}

    emit({"type": "progress", "step": f"{env}_tf_destroy", "percentage": 60})
    emit({"type": "message", "role": "assistant", "content": f"Destroying infrastructure for '{env}'..."})
    destroy = await _terraform.destroy_streaming(
        tf_dir,
        auto_approve=True,
        on_line=_fwd,
    )
    if not destroy.ok:
        error = _extract_tf_error(destroy.stderr or destroy.stdout)
        left = _terraform.resources(tf_dir)
        if left:
            error += f"\nStill in AWS, and may cost money: {', '.join(left)}"
        return {"success": False, "error": error}

    emit({"type": "progress", "step": f"{env}_destroy_done", "percentage": 100})
    return {"success": True}


def _write_for_destroy(project_path: Path, env: str, branch: str | None, tf_dir: Path) -> str | None:
    """Prepares Terraform on a machine that did not deploy the environment, such as a CI runner."""
    from ...providers import get_provider

    provider, label = get_provider("aws"), environment_label(project_path, env, branch)
    backend, files = None, {}
    if get_config().state_backend == "remote":
        backend, problem = prepare_state(provider, project_slug(project_path), env, label)
        if problem:
            return problem
        files["backend.hcl"] = backend_file(backend)
    generator = TerraformGenerator()
    files["main.tf"] = generator.generate_for_destroy(
        resource_project(project_path, label), label, provider.region, backend)
    own_folder(project_path)
    generator.write(files, tf_dir)
    return None


def _remove_protection_in_aws(project_path: Path, env: str, branch: str | None, tf_dir: Path) -> str | None:
    """The same as ``_remove_protection`` when only the state is here."""
    from ...providers import get_provider

    label = environment_label(project_path, env, branch)
    try:
        mirror.remove_protection(f"{resource_project(project_path, label)}-{label}",
                                 get_provider("aws").region, _terraform.resources(tf_dir))
    except Exception as exc:  # noqa: BLE001 — whatever AWS answers, it is still protected
        return f"Could not remove the deletion protection of '{env}': {_redact_secrets(str(exc))}"
    return None


async def _remove_protection(tf_dir: Path, env: str, on_line) -> str | None:
    """Lets AWS delete what prod and its mirrors protect. Only runs once a person has confirmed
    the environment. Returns the error, if any.

    It only touches what still exists: aiming at something already deleted would
    create it again.
    """
    if 'variable "deletion_protection"' not in _read(tf_dir / "main.tf"):
        return None
    protected = [r for r in _terraform.resources(tf_dir) if r in ("aws_rds_cluster.main", "aws_lb.main")]
    if (env != "prod" and env not in MIRRORS) or not protected:
        return None
    _emitter_var.get()({"type": "message", "role": "assistant", "content": f"Removing the deletion protection of '{env}'..."})
    result = await _terraform.apply_streaming(
        tf_dir, vars={"deletion_protection": "false"}, auto_approve=True, targets=protected, on_line=on_line)
    return None if result.ok else _extract_tf_error(result.stderr or result.stdout)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


async def _deploy_local(project_path: Path, analysis, proposal) -> dict:
    """Creates the infrastructure in AWS Emulator and runs the application in Docker."""
    emit = _emitter_var.get()
    emit({"type": "progress", "step": "local_preflight", "percentage": 65})
    project_path = project_path.resolve()
    tf_dir = project_path / ".aetherdeploy" / "terraform" / "local"

    if not _docker.is_available():
        return {"success": False, "error": "Docker is not available on this machine; the local environment needs it"}
    if not _terraform.is_available():
        return {"success": False, "error": "Terraform is not available on this machine; the local environment needs it"}
    if analysis is None or proposal is None:
        return {"success": False, "error": "Missing project analysis or proposal — cannot deploy locally"}
    if not tf_dir.exists():
        return {"success": False, "error": f"No Terraform configuration found at {tf_dir}. Run generation first."}

    port = app_port(analysis)
    previous = _own_compose_file(project_path)
    if emulator_runner.port_is_busy(port) and not (
        previous and _docker.publishes(previous, emulator_runner.SERVICE, port)
    ):
        return {"success": False, "error": f"Port {port} is in use by another program. Stop it and deploy again."}
    if previous:
        stopped = await asyncio.to_thread(_docker.down, previous)
        if not stopped.ok:
            return {"success": False, "error": f"docker compose down failed: {_redact_secrets(stopped.stderr)}"}

    compose_file = project_path / ".aetherdeploy" / "docker-compose.yml"
    _forget_local_state(project_path)
    try:
        emulator = emulator_runner.for_project(project_path, port)
        emulator.prepare()
        _write_local_files(project_path, compose_file, analysis, proposal, emulator)
        resources = await _start_locally(compose_file, tf_dir, emulator, proposal.region)
        await _wait_for_app(compose_file, port, analysis)
    except (EmulatorError, _LocalDeployError) as exc:
        await asyncio.to_thread(_docker.down, compose_file)
        _forget_local_state(project_path)
        return {"success": False, "error": _redact_secrets(str(exc))}

    emit({"type": "progress", "step": "local_done", "percentage": 100})
    return {
        "success": True,
        "endpoints": _docker_urls(port),
        "emulated": resources,
        "emulator_url": emulator.url,
        "compose_file": str(compose_file),
    }


class _LocalDeployError(RuntimeError):
    """A step of the local deployment failed; its message is for the person."""


def _docker_urls(port: int) -> list[str]:
    return [f"http://localhost:{port}"]


def _write_local_files(project_path: Path, compose_file: Path, analysis, proposal, emulator) -> None:
    compose_file.write_text(_composer.generate(analysis, proposal, project_path, emulator), encoding="utf-8")
    if detect_dockerfile(project_path) is None:
        dockerfile = project_path / GENERATED_DOCKERFILE
        dockerfile.parent.mkdir(parents=True, exist_ok=True)
        dockerfile.write_text(_composer.generate_dockerfile(analysis, project_path), encoding="utf-8")
        dockerfile.with_name("Dockerfile.dockerignore").write_text(GENERATED_DOCKERIGNORE, encoding="utf-8")


async def _start_locally(compose_file: Path, tf_dir: Path, emulator, region: str) -> list[str]:
    """Starts the emulator, applies Terraform in it and then starts the application."""
    emit = _emitter_var.get()

    def say(step: str, percentage: int, content: str) -> None:
        emit({"type": "progress", "step": step, "percentage": percentage})
        emit({"type": "message", "role": "assistant", "content": content})

    def forward(line: str) -> None:
        if line.strip():
            emit({"type": "message", "role": "assistant", "content": _redact_secrets(line)})

    say("emulator_up", 68, "Starting AWS Emulator (the first time, its image is built)...")
    started = await asyncio.to_thread(_docker.up, compose_file, (emulator_runner.SERVICE,))
    if not started.ok:
        raise _LocalDeployError(f"AWS Emulator could not start: {started.stderr}")
    await emulator_runner.wait_until_ready(emulator)
    emulator.share_with_app()

    terraform = _terraform.with_env(emulator.terraform_environment(region))
    say("tf_init", 76, "Initializing Terraform...")
    init = await terraform.init_streaming(tf_dir, on_line=forward)
    if not init.ok:
        raise _LocalDeployError(_extract_tf_error(init.stderr or init.stdout))
    say("tf_apply", 82, "Creating the infrastructure in AWS Emulator...")
    applied = await terraform.apply_streaming(tf_dir, auto_approve=True, on_line=forward)
    if not applied.ok:
        raise _LocalDeployError(_extract_tf_error(applied.stderr or applied.stdout))

    say("docker_up", 90, "Building and starting the application...")
    app = await asyncio.to_thread(_docker.up, compose_file, ("app",))
    if not app.ok:
        raise _LocalDeployError(f"The application could not start: {app.stderr[-2000:]}")
    return terraform.resources(tf_dir)


async def _wait_for_app(compose_file: Path, port: int, analysis) -> None:
    """Returns once the application answers. Any answer that is not a server
    error counts: an API may have nothing at ``/``."""
    emit = _emitter_var.get()
    emit({"type": "progress", "step": "local_healthcheck", "percentage": 95})
    timeout = _health_timeout_for_env("local")
    probe = asyncio.create_task(check_endpoints(
        _docker_urls(port), analysis=analysis, timeout_s=timeout, interval_s=1.0, accept=lambda status: status < 500,
    ))
    reason = f"did not answer at http://localhost:{port} within {timeout:.0f}s"
    try:
        while not probe.done():
            await asyncio.wait({probe}, timeout=2)
            if not probe.done() and await asyncio.to_thread(_docker.has_exited, compose_file, "app"):
                reason = "stopped right after starting"
                break
        else:
            if probe.result().ok:
                return
    finally:
        probe.cancel()
    logs = await asyncio.to_thread(_docker.logs, compose_file, "app", 30)
    raise _LocalDeployError(f"The application {reason}. Its last log lines:\n{logs.stdout or logs.stderr}")


async def _deploy_prod(project_path: Path, analysis, proposal, env: str, version=None,
                       approved: str | None = None) -> dict:
    """Deploys with Terraform to the specified environment; with ``approved``, exactly that plan."""
    emit = _emitter_var.get()
    tf_dir = terraform_folder(project_path, env)
    about: dict = {}
    if approved:
        try:
            about = await asyncio.to_thread(
                plans.restore, releases_of(project_path, _region(proposal)).store, approved, env, version, tf_dir)
        except Exception as exc:  # noqa: BLE001 — a plan that cannot be checked is not applied
            return {"success": False, "error": _redact_secrets(str(exc))}
    if not tf_dir.exists():
        return {"success": False, "error": f"No Terraform configuration found at {tf_dir}"}

    if not _terraform.is_available():
        return {"success": False, "error": "terraform CLI is not available"}

    def _fwd(line: str) -> None:
        if line.strip():
            emit({"type": "message", "role": "assistant", "content": _redact_secrets(line)})

    emit({"type": "progress", "step": "tf_init", "percentage": 68})
    emit({"type": "message", "role": "assistant", "content": "Initializing Terraform (downloading providers)..."})
    init = await _terraform.init_streaming(tf_dir, on_line=_fwd)
    if not init.ok:
        return {"success": False, "error": _extract_tf_error(init.stderr or init.stdout)}

    if not approved:
        emit({"type": "progress", "step": "tf_plan", "percentage": 78})
        emit({"type": "message", "role": "assistant", "content": "Calculating change plan (terraform plan)..."})
        plan = await _terraform.plan_streaming(tf_dir, on_line=_fwd)
        if not plan.ok:
            return {"success": False, "error": _extract_tf_error(plan.stderr or plan.stdout)}

    emit({"type": "progress", "step": "tf_apply", "percentage": 84})
    emit({"type": "message", "role": "assistant", "content": "Applying infrastructure..."})
    if approved:
        apply = await _terraform.apply_streaming(tf_dir, plan=plans.PLAN_FILE, on_line=_fwd)
        (tf_dir / plans.PLAN_FILE).unlink(missing_ok=True)  # it may hold secrets
        if not apply.ok and plans.is_stale(apply.stderr or apply.stdout):
            return {"success": False, "error": f"'{env}' changed after calculating the plan. Nothing was changed. Calculate another plan."}
    else:
        apply = await _terraform.apply_streaming(tf_dir, auto_approve=True, on_line=_fwd)
    running_now = await asyncio.to_thread(_check_version, project_path, tf_dir, proposal, env)
    if running_now.get("error") and (apply.ok or running_now["replaced"]):
        error = running_now["error"]
        if not apply.ok:  # it may have failed before reaching the version
            error += f"\nTerraform: {_extract_tf_error(apply.stderr or apply.stdout)}"
        return {"success": False, "error": error, "running_image": running_now["running_image"]}
    if not apply.ok:
        return {"success": False, "error": _extract_tf_error(apply.stderr or apply.stdout)}

    emit({"type": "progress", "step": "tf_output", "percentage": 98})
    outputs = _terraform.output(tf_dir).stdout
    endpoints = _extract_endpoints(outputs)
    try:
        package = await asyncio.to_thread(_publish_site, project_path, outputs, proposal, about.get("site"))
    except Exception as exc:  # noqa: BLE001 — whatever AWS answers, the site is not published
        return {"success": False, "error": f"The site could not be uploaded: {_redact_secrets(str(exc))}"}

    health = await _run_health_checks(endpoints, analysis, env)
    emit({"type": "progress", "step": "prod_done", "percentage": 100})
    result = {"endpoints": endpoints, "health": _health_to_dict(health)}
    if package:
        result["site_package"] = package
    if dashboard := _output_value(outputs, "dashboard_url"):
        result["dashboard"] = dashboard
        emit({"type": "message", "role": "assistant", "content": f"Dashboard of '{env}': {dashboard}"})
    if running_now:
        result["running_image"] = running_now["running_image"]
        emit({"type": "message", "role": "assistant", "content": f"Version running in '{env}': {running_now['running_image']}"})
    if not health.ok:
        return {**result, "success": False, "error": f"Post-deploy health checks failed:\n{health.summary()}"}
    return {**result, "success": True}


def _check_version(project_path: Path, tf_dir: Path, proposal, env: str) -> dict:
    """Which image is running, and an error unless it is the one just deployed.

    ECS goes back to the previous version by itself, so Terraform can finish well
    with the new one discarded. ``replaced`` says that AWS confirmed it.
    """
    try:
        wanted = json.loads(_read(tf_dir / "terraform.tfvars.json") or "{}").get("container_image")
    except json.JSONDecodeError:
        wanted = None
    if not wanted:
        return {}  # nothing was built: a static site

    label = environment_label(project_path, env)
    name = f"{resource_project(project_path, label)}-{label}"
    try:
        image = running.running_version(name, getattr(proposal, "region", None) or "us-east-1")
    except Exception as exc:  # noqa: BLE001 — not knowing is not a success
        return {"running_image": None, "replaced": False,
                "error": f"Could not check which version is running in '{env}': {_redact_secrets(str(exc))}"}
    if image == wanted:
        return {"running_image": image}
    if image:
        error = f"The new version is not running. The previous version is still running in '{env}': {image}"
    else:
        error = f"The new version is not running, and '{env}' has no previous version to go back to."
    return {"running_image": image, "replaced": True, "error": f"{error}\nIts logs are in CloudWatch: /ecs/{name}"}


def _publish_site(project_path: Path, outputs: str, proposal, package: str | None = None) -> str | None:
    """Uploads the files of a static site; does nothing for a server.

    ``package`` identifies the files that were approved. Without it, the ones here.
    """
    try:
        values = {name: output.get("value") for name, output in json.loads(outputs).items()}
    except (json.JSONDecodeError, AttributeError):
        return None
    if not values.get("s3_bucket"):
        return None
    region = _region(proposal)
    where = (values["s3_bucket"], values.get("distribution_id"), region)
    if package:
        uploaded = site.publish_package(releases_of(project_path, region).store, package, *where)
    else:
        uploaded = site.publish(project_path, *where)
    _emitter_var.get()({"type": "message", "role": "assistant", "content": f"{uploaded} files of the site uploaded."})
    return package


def _region(proposal) -> str:
    return getattr(proposal, "region", None) or "us-east-1"


def risks_of(state: AetherState, env: str) -> dict:
    """What a person accepted for ``env``, and the serious vulnerabilities nobody has fixed yet."""
    image = (state.get("image_builds") or {}).get(env) or {}
    policy = (state.get("policy_results") or {}).get(env) or {}
    accepted = [*policy.get("exceptions", []), *image.get("exceptions", [])]
    pending = image.get("pending_vulnerabilities")
    told = [f"Accepted until {one['until']}: {one['rule']}. {one['reason']}" for one in accepted]
    if pending:
        told.append(f"Serious vulnerabilities still without a fix: {pending}")
    return {"exceptions": accepted, "pending_vulnerabilities": pending, "told": told}


async def _calculate_plan(project_path: Path, proposal, env: str, version, state: AetherState) -> dict:
    """Calculates the plan of release, hotfix or prod and keeps it for the person to approve."""
    emit = _emitter_var.get()
    tf_dir = terraform_folder(project_path, env)
    if not _terraform.is_available():
        return {"success": False, "error": "terraform CLI is not available"}

    def _fwd(line: str) -> None:
        if line.strip():
            emit({"type": "message", "role": "assistant", "content": _redact_secrets(line)})

    emit({"type": "progress", "step": "tf_init", "percentage": 68})
    init = await _terraform.init_streaming(tf_dir, on_line=_fwd)
    if not init.ok:
        return {"success": False, "error": _extract_tf_error(init.stderr or init.stdout)}
    emit({"type": "progress", "step": "tf_plan", "percentage": 78})
    planned = await _terraform.plan_streaming(tf_dir, on_line=_fwd, out=plans.PLAN_FILE)
    if not planned.ok:
        return {"success": False, "error": _extract_tf_error(planned.stderr or planned.stdout)}
    shown = await asyncio.to_thread(_terraform.show_plan, tf_dir, plans.PLAN_FILE)
    if not shown.ok:
        return {"success": False, "error": _extract_tf_error(shown.stderr or shown.stdout)}

    cost = (state.get("cost_results") or {}).get(env) or {}
    monthly = cost.get("total_monthly_cost")
    said = f"${monthly:.2f}/month" if monthly and not cost.get("skipped_reason") else proposal.total_estimated_cost
    summary = plans.summary(env, version, plans.changes(shown.stdout), said, risks_of(state, env)["told"])
    about = version.record(env)
    store = releases_of(project_path, _region(proposal)).store
    if getattr(getattr(proposal, "metadata", None), "profile", None) == PROFILE_NANO:
        about["site"] = version.built["site"] if version.built else await asyncio.to_thread(site.save_package, store, project_path)
    try:
        name = await asyncio.to_thread(plans.save, store, tf_dir, about)
    except Exception as exc:  # noqa: BLE001 — without the plan there is nothing to approve
        return {"success": False, "error": f"The plan could not be saved: {_redact_secrets(str(exc))}"}
    return {"success": True, "plan": {"id": name, "summary": summary}}


async def _terraform_plan_env(project_path: Path, proposal, env: str) -> dict:
    """Initializes Terraform and calculates a plan for the given environment."""
    emit = _emitter_var.get()
    tf_dir = terraform_folder(project_path, env)
    if not tf_dir.exists():
        return {"success": False, "error": f"No Terraform configuration found at {tf_dir}"}

    if not _terraform.is_available():
        return {"success": False, "error": "terraform CLI is not available"}

    emit({"type": "progress", "step": f"{env}_tf_init", "percentage": 68})
    emit({
        "type": "message",
        "role": "assistant",
        "content": _deployment_preview(proposal, env, tf_dir),
    })

    def _fwd(line: str) -> None:
        line = line.strip()
        if line:
            emit({"type": "message", "role": "assistant", "content": _friendly_tf_line(_redact_secrets(line))})

    emit({
        "type": "message",
        "role": "assistant",
        "content": "Initializing Terraform with the remote provider backend...",
    })
    init = await _terraform.init_streaming(tf_dir, on_line=_fwd)
    if not init.ok:
        err = _extract_tf_error(init.stderr or init.stdout)
        return {"success": False, "error": err, "credential_error": _is_credential_error(err)}

    emit({"type": "progress", "step": f"{env}_tf_plan", "percentage": 86})
    emit({
        "type": "message",
        "role": "assistant",
        "content": f"Calculating changes for '{env}' with terraform plan...",
    })
    plan = await _terraform.plan_streaming(tf_dir, vars=_image_for_preview(tf_dir), on_line=_fwd)
    if not plan.ok:
        err = _extract_tf_error(plan.stderr or plan.stdout)
        return {"success": False, "error": err, "credential_error": _is_credential_error(err)}

    summary = _summarize_tf_plan(plan.stdout)
    emit({"type": "progress", "step": f"{env}_plan_ready", "percentage": 100})
    emit({"type": "message", "role": "assistant", "content": summary})
    return {"success": True, "summary": summary, "terraform_dir": str(tf_dir)}


def _image_for_preview(tf_dir: Path) -> dict[str, str] | None:
    """A plan builds nothing, so before the first deployment it shows a stand-in image."""
    built = "container_image" in _read(tf_dir / "terraform.tfvars.json")
    if built or 'variable "container_image"' not in _read(tf_dir / "main.tf"):
        return None
    return {"container_image": f"not-built-yet@sha256:{'0' * 64}"}


def _sanitize_branch(branch: str) -> str:
    """Convierte 'feature/user-auth' → 'userauth' (válido para Terraform workspace)."""
    sanitized = re.sub(r"[^a-zA-Z0-9]", "", branch.split("/")[-1])
    return sanitized[:20] or "feat"


def _output_value(terraform_output: str, name: str) -> str | None:
    try:
        return json.loads(terraform_output).get(name, {}).get("value")
    except (json.JSONDecodeError, AttributeError):
        return None


def _extract_endpoints(terraform_output: str) -> list[str]:
    """Extrae URLs del output JSON de terraform output."""
    try:
        data = json.loads(terraform_output)
        urls = []
        for key in ("app_url", "site_url", "endpoint", "url", "dns_name"):
            if key in data:
                urls.append(data[key].get("value", ""))
        return [u for u in urls if u]
    except (json.JSONDecodeError, AttributeError):
        return []


# ---------------------------------------------------------------------------
# Health checks (MEJORAS.md §2.4)
# ---------------------------------------------------------------------------

def _health_timeout_for_env(env: str) -> float:
    override = os.environ.get("AETHER_HEALTHCHECK_TIMEOUT_S")
    if override:
        try:
            return max(1.0, float(override))
        except ValueError:
            pass
    return 120.0 if env == "local" else 180.0


async def _run_health_checks(endpoints: list[str], analysis, env: str):
    """Polls deployment endpoints and reports the result through the emitter."""
    emit = _emitter_var.get()
    if os.environ.get("AETHER_HEALTHCHECK_DISABLED") == "1":
        from .health import HealthReport
        emit({"type": "message", "role": "assistant", "content": "Skipping post-deploy health checks (AETHER_HEALTHCHECK_DISABLED=1)."})
        return HealthReport()

    if not endpoints:
        from .health import HealthReport
        return HealthReport()

    emit({"type": "progress", "step": f"{env}_healthcheck", "percentage": 95})
    emit({
        "type": "message",
        "role": "assistant",
        "content": f"Probing {len(endpoints)} endpoint(s) for readiness...",
    })

    report = await check_endpoints(
        endpoints,
        analysis=analysis,
        timeout_s=_health_timeout_for_env(env),
        accept=lambda status: status < 500,  # as the balancer: an API may have nothing at "/"
    )

    if report.any_probed:
        emit({"type": "message", "role": "assistant", "content": report.summary()})
    return report


def _health_to_dict(report) -> dict:
    return {
        "ok": report.ok,
        "checks": [
            {
                "url": c.url,
                "status": c.status,
                "http_status": c.http_status,
                "latency_ms": c.latency_ms,
                "attempts": c.attempts,
                "error": c.error,
            }
            for c in report.checks
        ],
    }


def _extract_tf_error(raw: str) -> str:
    """Extrae las líneas de error más relevantes del output de Terraform.

    Terraform escribe sus errores con el formato '│ Error: ...' o 'Error: ...'.
    Extrae esas líneas en lugar de truncar desde el inicio.
    """
    raw = _redact_secrets(raw)
    lines = raw.splitlines()
    if "Error acquiring the state lock" in raw:
        who = next((line.split("Who:")[1].strip() for line in lines if "Who:" in line), "another run")
        return f"The environment is busy: {who} is changing it. Nothing was changed; try again when it finishes."
    error_lines = [
        line for line in lines
        if "Error:" in line or line.startswith("│") or line.strip().lower().startswith("error")
    ]
    if error_lines:
        return "\n".join(error_lines[:20])
    # Fallback: últimas 800 chars (donde suelen estar los errores en Terraform)
    return raw[-800:] if len(raw) > 800 else raw


def _deployment_preview(proposal, env: str, tf_dir: Path) -> str:
    provider = getattr(proposal, "provider", "cloud")
    region = getattr(proposal, "region", "unknown region")
    services = getattr(proposal, "services", []) or []
    lines = [
        f"Plan for '{env}': Terraform will use provider {provider.upper()} in {region}.",
        f"IaC directory: {tf_dir}",
    ]
    if services:
        rendered = ", ".join(f"{svc.service_name} ({svc.purpose})" for svc in services[:6])
        lines.append(f"Resources to preview: {rendered}.")
    return "\n".join(lines)


def _friendly_tf_line(line: str) -> str:
    if line.startswith("Terraform has been successfully initialized"):
        return "Terraform initialized successfully."
    if line.startswith("Terraform will perform the following actions"):
        return "Terraform calculated the following planned actions:"
    if line.startswith("Plan: "):
        return _summarize_tf_plan(line)
    return line


def _summarize_tf_plan(raw: str) -> str:
    match = re.search(r"Plan:\s*(\d+)\s+to add,\s*(\d+)\s+to change,\s*(\d+)\s+to destroy", raw)
    if match:
        add, change, destroy = match.groups()
        return (
            "Terraform summary: "
            f"{add} to create, {change} to modify, {destroy} to destroy. "
            "No changes were applied."
        )
    if "No changes." in raw:
        return "Terraform summary: no pending changes. No changes were applied."
    return "Terraform summary: plan calculated. No changes were applied."


def _redact_secrets(text: str) -> str:
    """Oculta valores de credenciales conocidos antes de enviarlos al frontend."""
    redacted = redact(text)
    for key in (
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "AZURE_CLIENT_ID",
        "AZURE_CLIENT_SECRET",
        "AZURE_TENANT_ID",
    ):
        value = os.environ.get(key)
        if value and len(value) >= 4:
            redacted = redacted.replace(value, "[REDACTED]")
    redacted = re.sub(r"AKIA[0-9A-Z]{16}", "[REDACTED_AWS_ACCESS_KEY]", redacted)
    redacted = re.sub(
        r"(?i)(secret_access_key|client_secret|token|password)\s*=\s*['\"]?[^'\"\s]+",
        r"\1=[REDACTED]",
        redacted,
    )
    return redacted
