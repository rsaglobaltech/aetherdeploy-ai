"""Known vulnerabilities of an image, found by Grype."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .exceptions import HOW, Accepted, Exceptions

SERIOUS = ("critical", "high")
_TIMEOUT_S = 900  # the first time it downloads its database
_SHOWN = 10
MISSING = "Grype is not installed, and it must check the image. Install it: https://github.com/anchore/grype#installation"


class ScanError(RuntimeError):
    """The image could not be checked, said for the person."""


@dataclass(frozen=True)
class Vulnerability:
    name: str
    severity: str
    package: str
    installed: str
    fixed_in: str                     # empty: nobody has fixed it yet
    aliases: tuple[str, ...] = ()     # the same one, as other databases call it

    @property
    def names(self) -> tuple[str, ...]:
        return (self.name, *self.aliases)

    def __str__(self) -> str:
        return f"{self.severity} {self.name} in {self.package} {self.installed}, fixed in {self.fixed_in}"


@dataclass
class Verdict:
    blocking: list[Vulnerability] = field(default_factory=list)
    pending: int = 0                  # serious, and without a fix
    accepted: list[Accepted] = field(default_factory=list)


def is_available() -> bool:
    return shutil.which("grype") is not None


def scan(image: str) -> list[Vulnerability]:
    """What Grype knows about ``image``: ``docker:name:tag`` or ``registry:name@digest``."""
    if not is_available():
        raise ScanError(MISSING)
    # In an empty folder and with its own configuration: one in the project could hide findings.
    with tempfile.TemporaryDirectory() as folder:
        config = Path(folder) / "own.yaml"
        config.write_text("check-for-app-update: false\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("GRYPE_") or k.startswith("GRYPE_DB_")}
        try:
            done = subprocess.run(
                ["grype", image, "--config", str(config), "--platform", "linux/amd64", "--output", "json"],
                cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8", timeout=_TIMEOUT_S)
        except subprocess.TimeoutExpired as exc:
            raise ScanError(f"Grype did not finish checking the image in {_TIMEOUT_S // 60} minutes.") from exc
        except OSError as exc:
            raise ScanError(f"Grype could not start: {exc}") from exc
    if done.returncode != 0:
        raise ScanError(f"Grype could not check the image: {done.stderr.strip()[-500:] or f'code {done.returncode}'}")
    try:
        return _parse(json.loads(done.stdout))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ScanError(f"Grype gave an answer that cannot be read: {exc!r}") from exc


def _parse(answer: dict) -> list[Vulnerability]:
    found: dict[tuple, Vulnerability] = {}
    for match in answer["matches"]:
        its, package = match["vulnerability"], match["artifact"]
        fix = its.get("fix") or {}
        fixed_in = ", ".join(fix.get("versions") or []) or "a later version"
        one = Vulnerability(
            name=its["id"], severity=str(its.get("severity") or "unknown").lower(),
            package=package["name"], installed=package.get("version") or "?",
            fixed_in=fixed_in if fix.get("state") == "fixed" else "",
            aliases=tuple(other["id"] for other in match.get("relatedVulnerabilities") or [] if other["id"] != its["id"]))
        found[(one.name, one.package, one.installed)] = one
    return list(found.values())


def judge(found: list[Vulnerability], exceptions: Exceptions) -> Verdict:
    """Only what is serious and already has a fix stops a deployment."""
    verdict = Verdict()
    for one in sorted(found, key=lambda v: (v.severity, v.name)):  # critical before high
        if one.severity not in SERIOUS:
            continue
        accepted = exceptions.of(*one.names)
        if not one.fixed_in:
            verdict.pending += 1
        elif accepted is None:
            verdict.blocking.append(one)
        elif accepted not in verdict.accepted:
            verdict.accepted.append(accepted)
    return verdict


def why_blocked(verdict: Verdict, exceptions: Exceptions) -> str:
    lines = [f"The image has {len(verdict.blocking)} serious vulnerabilities that are already fixed:"]
    lines += [f"  {one}{exceptions.why_expired(*one.names)}" for one in verdict.blocking[:_SHOWN]]
    if len(verdict.blocking) > _SHOWN:
        lines.append(f"  and {len(verdict.blocking) - _SHOWN} more")
    return "\n".join([*lines, f"Update the base image and the packages. {HOW}"])
