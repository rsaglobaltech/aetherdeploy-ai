"""Finds the health route an application really has.

A balancer that asks for a route nobody answers keeps every task unhealthy, so a
usual name is not enough: the route must appear in the code of the project.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from ..models import ProjectAnalysis

_ROUTES = ("/healthz", "/health", "/api/health")
_CODE = {".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx", ".py", ".go", ".java", ".kt", ".rb"}
_SKIP = {"node_modules", "dist", "build", "target", "vendor", "venv", "coverage",
         "test", "tests", "__tests__", "__pycache__"}
_TESTS = re.compile(r"(^test_|[._]test\.|[._]spec\.|Test\.\w+$)")
_MAX_FILES, _MAX_BYTES = 2000, 256 * 1024


def find_health_path(project_path: Path, analysis: ProjectAnalysis) -> str | None:
    """The health route of the project, or None when its code shows none."""
    if any("spring" in framework.lower() for framework in analysis.frameworks or []):
        build = "".join(_read(project_path / name) for name in ("pom.xml", "build.gradle", "build.gradle.kts"))
        return "/actuator/health" if "actuator" in build else None

    found: set[str] = set()
    for path in _code_files(project_path):
        text = _read(path)
        found |= {route for route in _ROUTES if re.search(rf"""["'`]{re.escape(route)}/?["'`]""", text)}
        if _ROUTES[0] in found:
            break
    return next((route for route in _ROUTES if route in found), None)


def _code_files(root: Path):
    seen = 0
    for folder, folders, files in os.walk(root):
        folders[:] = sorted(f for f in folders if f not in _SKIP and not f.startswith("."))
        for name in sorted(files):
            if Path(name).suffix in _CODE and not _TESTS.search(name):
                seen += 1
                if seen > _MAX_FILES:
                    return
                yield Path(folder, name)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace") if path.stat().st_size <= _MAX_BYTES else ""
    except OSError:
        return ""
