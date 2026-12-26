"""Container image build & push node (MEJORAS.md §2.1).

Sits between ``generation`` and ``execution``. For every target environment
that needs a container image (i.e. not ``local`` and not ``feature``):

1. Detects the project Dockerfile.
2. Ensures the registry exists for the configured provider (ECR for AWS).
3. Authenticates Docker against the registry with an ephemeral token.
4. Builds the image tagged with the current git SHA and ``latest``.
5. Checks its known vulnerabilities, and stops when a serious one has a fix.
6. Pushes both tags.
7. Writes ``terraform.tfvars`` so the existing apply picks up
   ``var.image_uri``.

If anything fails the node records the error in ``AetherState["errors"]`` and
the graph short-circuits to the end — the operator can rerun once the issue
(missing Dockerfile, registry permissions, docker daemon) is resolved.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from ...docker.builder import (
    BuildResult,
    build_image,
    compute_image_tag,
    detect_dockerfile,
    docker_login,
    is_docker_available,
    push_image,
)
from ...models import PROFILE_NANO
from ...policy import exceptions, images
from ...projects import project_slug, terraform_folder
from ..context import _emitter_var
from ..state import AetherState


SKIP_ENVS: frozenset[str] = frozenset({"local"})


def _is_build_disabled() -> bool:
    return os.environ.get("AETHER_BUILD_DISABLED") == "1"


def _envs_needing_image(state: AetherState) -> list[str]:
    requested = state.get("requested_action") or "deploy"
    if requested != "deploy":
        return []
    envs = state.get("target_environments") or []
    return [env for env in envs if env not in SKIP_ENVS]


async def build_node(state: AetherState) -> dict:
    """Builds and pushes the container image for every cloud target environment."""
    emit = _emitter_var.get()
    project_path = Path(state.get("project_path") or ".")
    proposal = state.get("architecture_proposal")
    dry_run = state.get("dry_run", False)

    if _is_build_disabled():
        if any((state.get("versions") or {}).values()):
            # What runs would be an earlier image, and it would be recorded as this version.
            error = "AETHER_BUILD_DISABLED is not accepted in release, hotfix or prod: the version must be the one of this code."
            return {"current_step": "build_error", "errors": [*state.get("errors", []), error]}
        emit({"type": "message", "role": "assistant", "content": "Skipping image build (AETHER_BUILD_DISABLED=1)."})
        return {"current_step": "build_skipped"}

    if dry_run:
        return {"current_step": "build_skipped"}

    targets = _envs_needing_image(state)
    if not targets:
        return {"current_step": "build_skipped"}

    if proposal is None:
        return {
            "current_step": "build_error",
            "errors": [*state.get("errors", []), "No architecture proposal — cannot build image"],
        }

    if getattr(getattr(proposal, "metadata", None), "profile", None) == PROFILE_NANO:
        return {"current_step": "build_skipped"}  # a static site has files, not an image

    results: dict[str, dict] = {}
    prod = (state.get("versions") or {}).get("prod")
    if prod and prod.built and prod.built.get("image"):
        image = prod.built["image"]
        # Again: what was validated days ago may have a vulnerability known since.
        checked = await _check_validated(project_path, image, getattr(proposal, "region", None) or "us-east-1", emit)
        if checked.get("error"):
            return {"current_step": "build_error", "errors": [*state.get("errors", []), f"prod: {checked['error']}"]}
        _write_tfvars(project_path, "prod", {"container_image": image, "image_uri": image})
        emit({"type": "message", "role": "assistant", "content": f"prod receives the image validated as v{prod.number}: {image}"})
        results["prod"] = {"ok": True, "image_uri": image, **checked}
        targets = [env for env in targets if env != "prod"]
        if not targets:
            return {"current_step": "build_done", "image_builds": results}

    dockerfile = detect_dockerfile(project_path)
    if dockerfile is None:
        emit({
            "type": "message",
            "role": "assistant",
            "content": (
                "No Dockerfile found — skipping image build. Lambda zip packaging and "
                "buildless deploys still work; container compute (Fargate, Cloud Run, "
                "Container Apps) will fail until a Dockerfile is added."
            ),
        })
        return {"current_step": "build_skipped"}

    if not is_docker_available():
        return {
            "current_step": "build_error",
            "errors": [*state.get("errors", []), "Docker CLI is not available — cannot build image"],
        }

    provider = (getattr(proposal, "provider", "") or "").lower()
    if provider != "aws":
        emit({
            "type": "message",
            "role": "assistant",
            "content": (
                f"Image push for provider '{provider}' is not implemented yet (only AWS/ECR). "
                "Skipping build — apply will require an externally pushed image."
            ),
        })
        return {"current_step": "build_skipped"}

    tag = compute_image_tag(project_path)
    project_name = project_slug(project_path)
    errors: list[str] = []

    for env in targets:
        env_result = await _build_and_push_aws(
            project_path=project_path,
            project_name=project_name,
            env=env,
            tag=tag,
            proposal=proposal,
            emit=emit,
        )
        results[env] = env_result
        if not env_result.get("ok"):
            errors.append(f"{env}: {env_result.get('error', 'build failed')}")

    if errors:
        return {
            "current_step": "build_error",
            "errors": [*state.get("errors", []), *errors],
            "image_builds": results,
        }

    return {
        "current_step": "build_done",
        "image_builds": results,
        "messages": [
            *state.get("messages", []),
            {
                "role": "assistant",
                "content": (
                    "Image built and pushed for: "
                    + ", ".join(f"{env}={r['image_uri']}" for env, r in results.items())
                ),
            },
        ],
    }


async def _build_and_push_aws(
    project_path: Path,
    project_name: str,
    env: str,
    tag: str,
    proposal,
    emit,
) -> dict:
    """ECR-specific bootstrap, login, build, push for a single environment."""
    from ...providers.aws.registry import (
        EcrError,
        derive_repository_name,
        ensure_ecr_repository,
        get_ecr_credentials,
    )

    if not images.is_available():
        return {"ok": False, "error": images.MISSING}  # before building for nothing

    region = getattr(proposal, "region", None) or "us-east-1"
    repo_name = derive_repository_name(project_name, env)

    emit({"type": "progress", "step": f"{env}_ecr_bootstrap", "percentage": 55})
    emit({"type": "message", "role": "assistant", "content": f"Ensuring ECR repository '{repo_name}' in {region}..."})

    try:
        repo = ensure_ecr_repository(repo_name, region=region)
        creds = get_ecr_credentials(region)
    except EcrError as exc:
        return {"ok": False, "error": str(exc)}

    emit({"type": "progress", "step": f"{env}_docker_login", "percentage": 58})
    login = await docker_login(
        creds.registry,
        creds.username,
        creds.password,
        on_line=lambda line: emit({"type": "message", "role": "assistant", "content": line}),
    )
    if not login.ok:
        return {"ok": False, "error": login.error or "docker login failed"}

    emit({"type": "progress", "step": f"{env}_docker_build", "percentage": 62})
    emit({"type": "message", "role": "assistant", "content": f"Building image {repo.uri}:{tag} (platform linux/amd64)..."})
    build = await build_image(
        project_path=project_path,
        image_uri=repo.uri,
        tag=tag,
        on_line=lambda line: emit({"type": "message", "role": "assistant", "content": line}),
    )
    if not build.ok:
        return {"ok": False, "error": build.error or "docker build failed"}

    checked = await _check(project_path, f"docker:{build.image_uri}", emit)
    if checked.get("error"):
        return {"ok": False, "error": checked["error"]}

    emit({"type": "progress", "step": f"{env}_docker_push", "percentage": 66})
    emit({"type": "message", "role": "assistant", "content": f"Pushing {build.image_uri}..."})
    push = await push_image(
        build.image_uri,  # already includes the SHA tag
        on_line=lambda line: emit({"type": "message", "role": "assistant", "content": line}),
    )
    if not push.ok:
        return {"ok": False, "error": push.error or "docker push failed"}

    # By digest, so what runs is exactly what was built. Without one the tag goes
    # on, and the template refuses it before anything changes.
    image_uri = f"{repo.uri}@{push.digest}" if push.digest else (build.image_uri or f"{repo.uri}:{tag}")
    # Templates declare `var.container_image`; aliasing here keeps Terraform
    # picking the freshly pushed tag without rewriting the templates.
    tfvars_path = _write_tfvars(
        project_path,
        env,
        {"container_image": image_uri, "image_uri": image_uri},
    )

    return {
        "ok": True,
        "image_uri": image_uri,
        "registry": repo.registry,
        "repository": repo.uri,
        "tag": tag,
        "tfvars": str(tfvars_path),
        **checked,
    }


async def _check(project_path: Path, image: str, emit) -> dict:
    """``error`` when the image must not be deployed; otherwise, what is left in it."""
    emit({"type": "message", "role": "assistant", "content": "Checking the known vulnerabilities of the image..."})
    accepted = exceptions.load(project_path)
    if accepted.problem:
        return {"error": accepted.problem}
    try:
        verdict = images.judge(await asyncio.to_thread(images.scan, image), accepted)
    except images.ScanError as exc:
        return {"error": str(exc)}
    if verdict.blocking:
        return {"error": images.why_blocked(verdict, accepted)}
    emit({"type": "message", "role": "assistant", "content":
          f"No serious vulnerability with a fix. Serious ones still without a fix: {verdict.pending}."})
    return {"pending_vulnerabilities": verdict.pending, "exceptions": [one.to_dict() for one in verdict.accepted]}


async def _check_validated(project_path: Path, image: str, region: str, emit) -> dict:
    """The same for an image that is already in the registry, by its digest."""
    from ...providers.aws.registry import EcrError, get_ecr_credentials

    try:
        creds = await asyncio.to_thread(get_ecr_credentials, region)
    except EcrError as exc:
        return {"error": f"The validated image cannot be checked: {exc}"}
    login = await docker_login(creds.registry, creds.username, creds.password, on_line=lambda line: None)
    if not login.ok:
        return {"error": f"The validated image cannot be checked: {login.error or 'docker login failed'}"}
    return await _check(project_path, f"registry:{image}", emit)


def _write_tfvars(project_path: Path, env: str, vars: dict[str, str]) -> Path:
    """Persists Terraform variable values so the existing apply step picks them up.

    A JSON-encoded tfvars file (``terraform.tfvars.json``) is preferred over
    HCL because it serializes safely without quoting heuristics.
    """
    tf_dir = terraform_folder(project_path, env)
    tf_dir.mkdir(parents=True, exist_ok=True)
    target = tf_dir / "terraform.tfvars.json"

    existing: dict[str, str] = {}
    if target.exists():
        try:
            existing = json.loads(target.read_text() or "{}")
        except json.JSONDecodeError:
            existing = {}
    existing.update(vars)
    target.write_text(json.dumps(existing, indent=2))
    return target
