"""The only list of deployment targets AetherDeploy accepts.

Every channel (conversation, CLI, SDK) and the agent itself validate against
this module, so an environment or a provider is either known or rejected:
nothing falls back to production.
"""
from __future__ import annotations

from collections.abc import Iterable

ENVIRONMENTS: tuple[str, ...] = ("local", "feature", "integration", "release", "hotfix", "prod")

# Environments that change a real cloud account.
REAL_ENVIRONMENTS: frozenset[str] = frozenset(ENVIRONMENTS) - {"local"}

# Same infrastructure as prod, with a copy of its data: where a version is validated.
MIRRORS: frozenset[str] = frozenset({"release", "hotfix"})

# GCP and Azure templates do not produce valid infrastructure yet.
SUPPORTED_PROVIDERS: frozenset[str] = frozenset({"aws"})

ENVIRONMENT_CHOICES = ", ".join(ENVIRONMENTS)


class InvalidTargetError(ValueError):
    """The requested environment or provider cannot be deployed to."""


def validate_environments(envs: Iterable[str] | None) -> list[str]:
    """Returns the environments without duplicates, or raises when none or unknown."""
    requested = list(dict.fromkeys(envs or []))
    if not requested:
        raise InvalidTargetError(f"Choose an environment: {ENVIRONMENT_CHOICES}.")
    unknown = [env for env in requested if env not in ENVIRONMENTS]
    if unknown:
        raise InvalidTargetError(
            f"Unknown environment: {', '.join(unknown)}. Valid environments: {ENVIRONMENT_CHOICES}."
        )
    return requested


def validate_provider(provider: str | None) -> str:
    """Returns the provider in lower case, or raises when it is not available."""
    name = (provider or "aws").lower()
    if name not in SUPPORTED_PROVIDERS:
        raise InvalidTargetError(f"Provider '{name}' is not supported yet: only AWS is available.")
    return name
