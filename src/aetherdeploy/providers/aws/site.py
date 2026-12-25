"""Publishes the files of a static site: S3 and the CloudFront cache."""
from __future__ import annotations

import hashlib
import io
import json
import mimetypes
import os
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

# Where the usual tools leave the compiled site.
_BUILT = ("dist", "build", "out", "_site", "public")
_WEB = {".html", ".htm", ".css", ".js", ".mjs", ".json", ".map", ".txt", ".xml", ".webmanifest", ".wasm", ".pdf",
        ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico", ".woff", ".woff2", ".ttf", ".otf",
        ".mp4", ".webm", ".mp3"}
_NOT_WEB = {"package.json", "package-lock.json", "tsconfig.json", "composer.json"}


def compiles(project_path: Path) -> bool:
    """Whether the project has a build step, so its own files are not the site."""
    try:
        package = json.loads((project_path / "package.json").read_text(encoding="utf-8"))
        return "build" in (package.get("scripts") or {})
    except (OSError, ValueError, AttributeError):
        return False


def folder_to_publish(project_path: Path) -> Path | None:
    """The compiled site, or the project itself when it has no build step."""
    built = _BUILT[:-1] if compiles(project_path) else _BUILT  # there, public/ is a source
    for name in built:
        folder = project_path / name
        # Angular writes dist/<project>/browser.
        for candidate in (folder, *sorted(folder.glob("*/browser")), *sorted(folder.glob("*"))):
            if (candidate / "index.html").is_file():
                return candidate
    if not compiles(project_path) and (project_path / "index.html").is_file():
        return project_path
    return None


def files_to_publish(project_path: Path) -> dict[str, Path]:
    """Key in the bucket → file. Hidden files never leave: ``.env`` is one."""
    root = folder_to_publish(project_path)
    if root is None:
        return {}
    files: dict[str, Path] = {}
    for folder, folders, names in os.walk(root):
        folders[:] = [f for f in folders if (not f.startswith(".") or f == ".well-known") and f != "node_modules"]
        for name in names:
            path = Path(folder, name)
            if name.startswith(".") or path.is_symlink():
                continue
            if root == project_path and (path.suffix.lower() not in _WEB or name in _NOT_WEB):
                continue
            files[path.relative_to(root).as_posix()] = path
    return files


def _client(name: str, region: str) -> Any:
    try:
        import boto3  # type: ignore[import]
    except ImportError as exc:
        raise RuntimeError("boto3 is required. Install with `pip install aetherdeploy[aws]`.") from exc
    return boto3.client(name, region_name=region)


def publish(project_path: Path, bucket: str, distribution_id: str | None, region: str) -> int:
    """Uploads the site and renews the cache. Returns how many files it uploaded."""
    return _upload(files_to_publish(project_path), bucket, distribution_id, region)


def save_package(store: Any, project_path: Path) -> str:
    """Keeps the compiled files, so prod receives these and not a new compilation. Returns their SHA-256."""
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w", zipfile.ZIP_DEFLATED) as package:
        for key, path in sorted(files_to_publish(project_path).items()):
            package.writestr(zipfile.ZipInfo(key), path.read_bytes())  # no dates: same files, same package
    digest = hashlib.sha256(content.getvalue()).hexdigest()
    store.write(f"sites/{digest}.zip", content.getvalue())
    return digest


def publish_package(store: Any, digest: str, bucket: str, distribution_id: str | None, region: str) -> int:
    content = store.read(f"sites/{digest}.zip")
    if content is None or hashlib.sha256(content).hexdigest() != digest:
        raise RuntimeError(f"the validated files {digest[:12]} are missing or were changed")
    with zipfile.ZipFile(io.BytesIO(content)) as package, tempfile.TemporaryDirectory() as folder:
        files = {name: Path(package.extract(name, folder)) for name in package.namelist()}
        return _upload(files, bucket, distribution_id, region)


def _upload(files: dict[str, Path], bucket: str, distribution_id: str | None, region: str) -> int:
    if not files:
        raise RuntimeError("there are no compiled files")
    s3 = _client("s3", region)
    # index.html last: until then the site points to files that are already there.
    for key in sorted(files, key=lambda k: (k.endswith(".html"), k)):
        kind = mimetypes.guess_type(key)[0] or "application/octet-stream"
        s3.upload_file(str(files[key]), bucket, key, ExtraArgs={"ContentType": kind})
    if distribution_id:
        _client("cloudfront", region).create_invalidation(
            DistributionId=distribution_id,
            InvalidationBatch={"Paths": {"Quantity": 1, "Items": ["/*"]}, "CallerReference": str(time.time_ns())})
    return len(files)
