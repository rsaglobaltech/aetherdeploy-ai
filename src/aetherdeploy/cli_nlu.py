"""Natural-language understanding helpers for the AetherDeploy CLI.

Provides intent detection (action / provider / environment) from free-form
text in English or Spanish, used by both the classic CLI and the stream mode.
"""
from __future__ import annotations

import difflib
import re

from .environments import ENVIRONMENTS

# ---------------------------------------------------------------------------
# Compiled patterns — ordered most-specific to least-specific; first match wins
# ---------------------------------------------------------------------------

_DESTROY_RE = re.compile(
    r"""(?ix)
    \b(
        destroy | tear[\s\-]?down | delete[\s\-]?all | remove[\s\-]+(all[\s\-])?resources |
        cleanup | clean[\s\-]up | wipe[\s\-]+(out|infrastructure) |
        # Spanish
        destruir | destruye | eliminar? | borrar? | limpiar | derribar |
        eliminar[\s\-]?todo | borrar[\s\-]?(todo|recursos|infraestructura) |
        destruir[\s\-]?(todo|recursos|infraestructura)
    )\b
""",
)

_PLAN_RE = re.compile(
    r"""(?ix)
    \b(
        plan | preview | previsuali[sz]ar? | show[\s\-]?changes? | dry[\s\-]?run |
        what[\s\-]would | estimate |
        # Spanish
        planifica? | planificar | planificaci[oó]n | muestra[\s\-]cambios |
        sin[\s\-]aplicar | calcular[\s\-]?plan
    )\b
""",
)

_INIT_RE = re.compile(
    r"""(?ix)
    \b(
        init | initialize | analyse | analyze | inspect | scan[\s\-]?project |
        detect[\s\-]?stack |
        # Spanish
        inicializar? | analizar? | escanear? | detectar[\s\-]stack
    )\b
""",
)

_EXPLICIT_DEPLOY_RE = re.compile(
    r"""(?ix)
    \b(
        deploy | launch | release | ship | push[\s\-]?to | go[\s\-]?live |
        # Spanish
        desplieg[ao] | desplegar | lanzar? | publicar?
    )\b
""",
)

_PROVIDER_RE = re.compile(
    r"""(?ix)
    \b(aws|amazon|gcp|google(?:[\s\-]cloud)?|azure|microsoft(?:[\s\-]azure)?)
    \b
""",
)

_PROVIDER_MAP: dict[str, str] = {
    "aws": "aws", "amazon": "aws",
    "gcp": "gcp", "google": "gcp", "googlecloud": "gcp",
    "azure": "azure", "microsoft": "azure", "microsoftazure": "azure",
}

# "pre-prod", "non-prod" or "/srv/prod/app" do not name the prod environment.
_ENV_RE = re.compile(
    r"""(?ix)
    (?<![\w\-/.])
    ( prod(?:uction)? | producci[oó]n | hotfix | feature | local | dev(?:elopment)? |
      integration (?!\s+tests?\b) | integraci[oó]n |
      # "release" is also a verb: "release this to prod" does not name the environment.
      (?: ^\s* | (?<=\bto\ ) | (?<=\bin\ ) | (?<=\ben\ ) | (?<=\ba\ ) | (?<=\bthe\ ) | (?<=\bla\ ) | (?<=\bde\ ) |
          (?<=\bfrom\ ) | (?<=\bdestroy\ ) | (?<=\bdestruye\ ) | (?<=\belimina\ ) | (?<=\bborra\ ) | (?<=\bdeploy\ ) |
          (?<=\bplan\ ) ) release (?: (?=\s*[.!]?\s*$) | (?<=\w\ release) ) )
    (?![\w\-/]|\.\w)
""",
)

_ENV_MAP: dict[str, str] = {
    "prod": "prod", "production": "prod", "producción": "prod", "produccion": "prod",
    "hotfix": "hotfix",
    "feature": "feature",
    "local": "local",
    "integration": "integration", "integración": "integration", "integracion": "integration",
    "release": "release",
    "dev": "feature", "development": "feature",
}

# Names people use for environments AetherDeploy does not have.
_OTHER_ENV_RE = re.compile(
    r"(?i)(?<![\w\-/.])(staging|stage|qa|uat|pre-?prod(?:uction|ucci[oó]n)?|non-?prod(?:uction)?)(?![\w\-/])"
)

_NEGATION_RE = re.compile(
    r"(?i)\b(don['’]?t|do\s+not|not|never|no|without|cannot|can['’]?t|won['’]?t|shouldn['’]?t|"
    r"nunca|jam[aá]s|tampoco|ni|sin|evita|avoid|stop)\b"
)
# "plan without applying" asks for a plan; it does not refuse one.
_WITHOUT_APPLYING_RE = re.compile(r"(?i)\b(without\s+apply(?:ing)?|sin[\s\-]aplicar)\b")

# Questions about an action. "Can you deploy…?" is a request, not one of these.
_QUESTION_RE = re.compile(
    r"(?i)(^|[¿,.;]\s*)\s*(how|what|why|when|which|where|who|should|would|could\s+i|can\s+i|is|are|does|did|if|"
    r"c[oó]mo|qu[eé]|por\s*qu[eé]|cu[aá]ndo|cu[aá]l|d[oó]nde|qui[eé]n|debo|deber[ií]a|puedo|si(?!\s*,))\b"
)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def detect_action(text: str) -> str | None:
    """Returns the action a phrase clearly asks for, or None.

    A negation, a question about an action, or a destroy next to another
    action are not clear requests: nothing is assumed from them.
    """
    plain = _WITHOUT_APPLYING_RE.sub(" ", text)
    if _NEGATION_RE.search(plain) or _QUESTION_RE.search(plain):
        return None

    text = _ENV_RE.sub(" ", text)  # "destroy release" does not ask to deploy
    destroys = bool(_DESTROY_RE.search(text))
    plans = bool(_PLAN_RE.search(text))
    deploys = bool(_EXPLICIT_DEPLOY_RE.search(text))
    if destroys:
        return None if plans or deploys else "destroy"
    if plans:
        return "plan"
    if deploys:
        return "deploy"
    if _INIT_RE.search(text):
        return "init"
    return None


def detect_provider(text: str) -> str | None:
    """Returns the cloud provider a phrase names, or None."""
    match = _PROVIDER_RE.search(text)
    if not match:
        return None
    return _PROVIDER_MAP.get(re.sub(r"[\s\-]", "", match.group(1).lower()))


def detect_environments(text: str) -> list[str]:
    """Returns the environments a phrase names, in order and without duplicates."""
    return list(dict.fromkeys(_ENV_MAP[m.group(1).strip().lower()] for m in _ENV_RE.finditer(text)))


def detect_unknown_environment(text: str) -> str | None:
    """Returns a word used as an environment that is not one: ``staging``, ``porduccion``."""
    other = _OTHER_ENV_RE.search(text)
    if other:
        return other.group(1)
    if detect_environments(text):
        return None
    for word in re.findall(r"(?<![\w\-/.])[^\W\d_]{4,}(?![\w\-/])", text.lower()):
        if difflib.get_close_matches(word, _ENV_MAP, n=1, cutoff=0.8):
            return word
    return None


def parse_requested_action(content: str) -> tuple[str | None, str]:
    """Map a user message (slash command or natural language) to (action, instruction).

    The action is None when the message does not clearly ask for one.
    """
    stripped = content.strip()
    parts = stripped.split(maxsplit=1)
    command = parts[0].lower() if stripped.startswith("/") else ""
    rest = parts[1] if len(parts) > 1 else ""

    if command == "/init":
        return "init", rest or "initialize this project"
    if command == "/plan":
        return "plan", rest or "plan the deployment of this project"
    if command == "/deploy":
        return "deploy", rest or "deploy this project"
    if command == "/destroy":
        return "destroy", rest or "destroy all resources for this project"

    return detect_action(stripped), stripped


def parse_env_reply(text: str) -> str | None:
    """Returns the environment an answer names, or None unless it names exactly one."""
    if _NEGATION_RE.search(text) or detect_unknown_environment(text):
        return None
    envs = detect_environments(text)
    return envs[0] if len(envs) == 1 and envs[0] in ENVIRONMENTS else None


def extract_path_hint(text: str) -> str | None:
    """Try to extract a valid directory path from a natural-language message."""
    from pathlib import Path

    patterns = [
        r'["\']([^"\']+)["\']',
        r'(?:^|\s)(~[/\w\-\.]+)',
        r'(?:^|\s)(/[\w/\-\.]+)',
        r'(?:at|in|from|of)\s+([\w\.~][/\w\-\.]+)',
        r'(\.\.?/[\w\-\.]+(?:/[\w\-\.]+)*)',
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            try:
                resolved = Path(candidate).expanduser().resolve()
                if resolved.is_dir():
                    return str(resolved)
            except Exception:
                pass
    return None


def resolve_project_path(candidate: str) -> str | None:
    """Resolve and validate a path string. Returns absolute path string, or None."""
    from pathlib import Path

    try:
        resolved = Path(candidate.strip().strip("\"'")).expanduser().resolve()
        if resolved.is_dir():
            return str(resolved)
    except Exception:
        pass
    return None
