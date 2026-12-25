"""Whether AetherDeploy can deploy a project to a real environment, and why not."""
from __future__ import annotations

from pathlib import Path

import yaml

from ..docker.builder import detect_dockerfile
from ..models import PROFILE_NANO, ApplicationTopology
from ..providers.aws.site import compiles, folder_to_publish


def applications(project_path: Path, topology: ApplicationTopology) -> list[str]:
    """Names of what would have to run on its own.

    Compose says it best: every service it builds. Without it, a Dockerfile at the
    root builds the whole repository, however many folders it has.
    """
    built = _built_by_compose(project_path)
    if built:
        return built
    if detect_dockerfile(project_path):
        return [project_path.resolve().name]
    return [service.name for service in topology.services]


def _built_by_compose(project_path: Path) -> list[str]:
    for name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
        try:
            services = (yaml.safe_load((project_path / name).read_text(encoding="utf-8")) or {}).get("services") or {}
            # A service with profiles only starts on request: tests, tools.
            return sorted(n for n, s in services.items() if s and s.get("build") and not s.get("profiles"))
        except (OSError, yaml.YAMLError, AttributeError):
            continue
    return []


def why_not_deployable(project_path: Path, topology: ApplicationTopology, *, deploying: bool) -> str | None:
    """The reason a real environment cannot receive this project, for the person."""
    found = applications(project_path, topology)
    if len(found) > 1:
        return (f"This project has {len(found)} applications: {', '.join(found)}. "
                "AetherDeploy deploys one application per project; open the folder of the one you want to deploy.")
    if not deploying:
        return None
    if topology.profile == PROFILE_NANO:
        if folder_to_publish(project_path) is None:
            how = "npm run build" if compiles(project_path) else "the build command of the project"
            return f"This static site has no compiled files. Run {how} and deploy again."
        return None
    if detect_dockerfile(project_path) is None:
        return "This application has no Dockerfile, so there is no image to run. Add a Dockerfile and deploy again."
    return None
