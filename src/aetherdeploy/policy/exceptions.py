"""Risks a person accepts for a while: which one, why and until when.

They live in the repository, so Git says who accepted each one, and a pull
request can discuss it.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

FILE = ".github/aetherdeploy/exceptions.json"
MAX_DAYS = 30
HOW = (f'Fix it, or accept it for {MAX_DAYS} days at most in {FILE}: '
       '[{"rule": "<id>", "reason": "<why>", "until": "YYYY-MM-DD"}]')


@dataclass(frozen=True)
class Accepted:
    rule: str
    reason: str
    until: str

    def to_dict(self) -> dict:
        return asdict(self)

    def __str__(self) -> str:
        return f"{self.rule}, accepted until {self.until}: {self.reason}"


@dataclass(frozen=True)
class Exceptions:
    valid: dict[str, Accepted]    # by rule, in capitals
    expired: dict[str, Accepted]
    problem: str | None = None    # why the file cannot be trusted, for the person

    def of(self, *names: str) -> Accepted | None:
        return next((self.valid[n.upper()] for n in names if n.upper() in self.valid), None)

    def why_expired(self, *names: str) -> str:
        """`` (…)`` when one of the names was accepted, and no longer is."""
        found = next((self.expired[n.upper()] for n in names if n.upper() in self.expired), None)
        return f" (its exception expired on {found.until})" if found else ""


def load(project: Path, today: date | None = None) -> Exceptions:
    today = today or date.today()
    file = project / FILE
    if not file.exists():
        return Exceptions({}, {})
    try:
        entries = json.loads(file.read_text(encoding="utf-8"))
        if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
            raise ValueError("it must be a list of exceptions")
    except (OSError, ValueError) as exc:
        return Exceptions({}, {}, f"{FILE} cannot be read: {exc}")

    valid, expired, problems = {}, {}, []
    for entry in entries:
        rule, reason, until = (str(entry.get(key) or "").strip() for key in ("rule", "reason", "until"))
        if not rule:
            problems.append("there is an exception without a rule")
            continue
        if not reason:
            problems.append(f"the exception for {rule} has no reason")
            continue
        try:
            last = date.fromisoformat(until)
        except ValueError:
            problems.append(f"the exception for {rule} needs a date like 2027-01-31 in \"until\"")
            continue
        if last > today + timedelta(days=MAX_DAYS):
            problems.append(f"the exception for {rule} lasts until {until}, more than {MAX_DAYS} days from now")
            continue
        (valid if last >= today else expired)[rule.upper()] = Accepted(rule, reason, until)
    return Exceptions(valid, expired, f"{FILE}: {'; '.join(problems)}." if problems else None)
