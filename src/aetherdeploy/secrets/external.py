"""Keys of the external services an application uses, such as PAYMENTS_API_KEY.

A person supplies them in the environment of the run. Terraform writes them when
it applies, as write-only values: they are in no plan and in no state.
"""
from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from pathlib import Path

from ..environments import MIRRORS
from ..models import PROFILE_NANO
from .detector import SecretSpec, detect_secrets

# What the template already gives to the application, by service.
_FROM_TEMPLATE = {"database": {"DATABASE_URL", "DB_URL", "DB_PASSWORD"}, "cache": {"REDIS_URL"}}
_PREFIX = "AETHER_SECRET_VALUE_"
ALERT_EMAIL = "AETHER_ALERT_EMAIL"


def external_keys(project_path: Path, proposal) -> list[SecretSpec]:
    """The keys the project declares and only a person can supply."""
    if os.environ.get("AETHER_SECRETS_DISABLED") == "1" or getattr(proposal, "provider", "aws") != "aws":
        return []
    if getattr(getattr(proposal, "metadata", None), "profile", None) == PROFILE_NANO:
        return []  # a static site has no server to keep a secret
    services = {service.purpose for service in getattr(proposal, "services", None) or []}
    given = set().union(*(names for service, names in _FROM_TEMPLATE.items() if service in services))
    return [spec for spec in detect_secrets(project_path) if spec.name not in given]


def variable_for(name: str, env: str) -> str:
    return f"{_PREFIX}{env.upper()}_{name}"


def value_for(name: str, env: str) -> str | None:
    """The key of this environment. A mirror of prod never takes one that was not given for it."""
    own = os.environ.get(variable_for(name, env))
    return own or (None if env in MIRRORS else os.environ.get(f"{_PREFIX}{name}")) or None


def why_not_supplied(project_path: Path, proposal, env: str) -> str | None:
    missing = [spec.name for spec in external_keys(project_path, proposal) if not value_for(spec.name, env)]
    if not missing:
        return None
    variables = ", ".join(variable_for(name, env) for name in missing)
    not_prod = " Use a test key, not the one of prod." if env in MIRRORS else ""
    return f"{env} needs its own {', '.join(missing)}. Set {variables} and try again.{not_prod}"


def why_nobody_is_told(env: str) -> str | None:
    """Prod needs somebody who learns that it fails."""
    if env != "prod":
        return None
    address = os.environ.get(ALERT_EMAIL, "").strip()
    if not address:
        return f"prod needs an address for its alerts. Set {ALERT_EMAIL}, in GitHub as a secret of 'prod-plan', and try again."
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
        return f"{ALERT_EMAIL} is not an email address."
    return None


@contextmanager
def supplied(project_path: Path, proposal, env: str):
    """Gives the keys, and in prod the address of its alerts, to the Terraform runs inside, and only to them."""
    values = {spec.name: value for spec in external_keys(project_path, proposal) if (value := value_for(spec.name, env))}
    if values:
        os.environ["TF_VAR_app_secrets"] = json.dumps(values)
    os.environ.pop("TF_VAR_alert_email", None)  # release and hotfix never send one
    if env == "prod" and os.environ.get(ALERT_EMAIL):
        os.environ["TF_VAR_alert_email"] = os.environ[ALERT_EMAIL].strip()
    try:
        yield
    finally:
        os.environ.pop("TF_VAR_app_secrets", None)
        os.environ.pop("TF_VAR_alert_email", None)


def redact(text: str) -> str:
    for name, value in os.environ.items():
        if (name.startswith(_PREFIX) or name == ALERT_EMAIL) and len(value.strip()) >= 4:
            text = text.replace(value.strip(), "[REDACTED]")
    return text
