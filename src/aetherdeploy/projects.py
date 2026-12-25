"""What identifies a project in the names of its infrastructure."""
from __future__ import annotations

from pathlib import Path


def project_slug(project_path: Path) -> str:
    return project_path.resolve().name.lower().replace(" ", "-").replace("_", "-") or "app"
