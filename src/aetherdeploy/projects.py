"""What identifies a project and each of its environments: names and folders."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .versions import WORKING_BRANCH, GitError, current_branch, version_of

# The shortest limit of what the templates create: the name of a balancer.
_LONGEST_NAME = 32

# Written by `aetherdeploy github init`: the name of the project and the account of each environment.
SETTINGS_FILE = ".github/aetherdeploy/settings.json"


def project_slug(project_path: Path) -> str:
    """The name of the project as AWS accepts it: lower case, starting with a letter.

    It is the one of the folder, unless the project was prepared for GitHub,
    where the folder is called like the repository.
    """
    try:
        name = _settings(project_path).get("name")
    except ValueError:
        name = None  # why_not_this_account refuses to deploy with it
    slug = re.sub(r"[^a-z0-9]+", "-", str(name or project_path.resolve().name).lower()).strip("-") or "app"
    return slug if slug[0].isalpha() else f"app-{slug}"


def environment_label(project_path: Path, env: str, branch: str | None = None) -> str:
    """What tells this environment from any other of the project.

    There is one feature environment per working branch and one integration
    environment per release; the rest are unique.
    """
    if env not in ("feature", "integration"):
        return env
    if branch is None:
        try:
            branch = current_branch(project_path)
        except GitError:
            branch = None
    if branch and env == "feature" and re.fullmatch(WORKING_BRANCH, branch):
        return f"feature-{_digest(branch, 8)}"
    if branch and env == "integration" and version_of(branch):
        return f"integration-{version_of(branch).replace('.', '-')}"
    return env


def resource_project(project_path: Path, label: str) -> str:
    """The project in the names ``<project>-<label>``, short enough for AWS."""
    slug = project_slug(project_path)
    room = _LONGEST_NAME - len(label) - 1
    return slug if len(slug) <= room else f"{slug[:room - 5].rstrip('-')}-{_digest(slug, 4)}"


def account_for(project_path: Path, env: str) -> str | None:
    """The AWS account ``env`` belongs to; None when the project does not say.
    Raises ValueError when what it says cannot be understood."""
    settings = _settings(project_path)
    if not settings:
        return None
    accounts = settings.get("accounts")
    account = accounts.get(env) if isinstance(accounts, dict) else None
    if not isinstance(account, str) or not re.fullmatch(r"[0-9]{12}", account):
        raise ValueError(f"{SETTINGS_FILE} does not have the account of {env}")
    return account


def _settings(project_path: Path) -> dict:
    try:
        text = (project_path / SETTINGS_FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise ValueError(f"{SETTINGS_FILE} cannot be read: {exc}") from exc
    settings = json.loads(text)
    if not isinstance(settings, dict) or not settings:
        raise ValueError(f"{SETTINGS_FILE} is not valid")
    return settings


def own_folder(project_path: Path) -> Path:
    """Where everything generated for a project lives. It keeps itself out of Git:
    it may hold the state, and it is not part of any version."""
    folder = project_path / ".aetherdeploy"
    folder.mkdir(parents=True, exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    return folder


def terraform_folder(project_path: Path, env: str, branch: str | None = None) -> Path:
    return project_path / ".aetherdeploy" / "terraform" / environment_label(project_path, env, branch)


def _digest(text: str, length: int) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:length]
