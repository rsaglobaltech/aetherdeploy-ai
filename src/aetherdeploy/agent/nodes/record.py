"""Remembers what ended well: the version validated, or the one published."""
from __future__ import annotations

from pathlib import Path

from ...environments import MIRRORS
from ...providers.aws.releases import releases_of
from ...versions import GitError, without
from ..state import AetherState


async def record_node(state: AetherState) -> dict:
    """Runs after the deployment and its migrations. Prod only accepts what this
    node recorded, so failing to record is an error, not a warning."""
    versions, result = state.get("versions") or {}, state.get("deployment_result")
    project = Path(state.get("project_path") or ".")
    region = getattr(state.get("architecture_proposal"), "region", None) or "us-east-1"
    said: list[str] = []
    for env, version in versions.items():
        done = (result.environments if result else {}).get(env) or {}
        built = {key: done[name] for key, name in (("image", "running_image"), ("site", "site_package")) if done.get(name)}
        if version is None or not done.get("success"):
            continue
        try:
            if not built or version.built and any(version.built.get(key) != value for key, value in built.items()):
                raise RuntimeError(f"what is running is not what was validated: {built or 'unknown'}")
            releases = releases_of(project, region)
            if env == "prod":
                releases.publish(version.record(env, **built))
                said += _after_publishing(project, version)
            else:
                releases.validate(version.record(env, **built))
                said.append(f"v{version.number} is validated. To publish it, merge {env}/{version.number} into main "
                            f"and create the tag v{version.number} there.")
        except Exception as exc:  # noqa: BLE001 — whatever failed, prod would not accept the version
            error = f"{env}: v{version.number} is running, but it could not be recorded: {exc}"
            return {"current_step": "record_error", "errors": [*state.get("errors", []), error]}
    if not said:
        return {"current_step": "recorded"}
    return {"current_step": "recorded", "notes": [*state.get("notes", []), *said],
            "messages": [*state.get("messages", []), {"role": "assistant", "content": "\n".join(said)}]}


def _after_publishing(project: Path, version) -> list[str]:
    said = [f"v{version.number} is in prod.",
            "Its alerts only arrive once somebody accepts the confirmation email that AWS sends to their address."]
    origin = (version.built or {}).get("environment")
    if origin in MIRRORS:  # not when going back to a published version
        said.append(f"'{origin}' may still be running, and it costs like prod: "
                    f"when you no longer need it, run aetherdeploy destroy --env {origin}.")
    try:
        behind = without(project, version.commit)
    except GitError:
        behind = []
    said += [f"{name} does not contain v{version.number} yet: merge main into {name}." for name in behind]
    return said
