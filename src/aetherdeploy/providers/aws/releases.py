"""What is remembered about each version: the one validated, the one published.

It lives next to the Terraform state, in the store of the account; or in the
project's folder when the state does too (AETHER_STATE_BACKEND=local).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class AlreadyExistsError(RuntimeError):
    """Something that is written once was going to be written again."""


class S3Store:
    def __init__(self, bucket: str, region: str, owner: str, client: Any = None) -> None:
        if client is None:
            import boto3  # type: ignore[import]
            client = boto3.client("s3", region_name=region)
        self._s3, self._where = client, {"Bucket": bucket, "ExpectedBucketOwner": owner}

    def read(self, key: str) -> bytes | None:
        try:
            return self._s3.get_object(Key=key, **self._where)["Body"].read()
        except Exception as exc:  # noqa: BLE001 — only "it is not there" is an answer
            if _code(exc) in ("NoSuchKey", "NoSuchBucket"):
                return None
            raise

    def write(self, key: str, data: bytes, once: bool = False) -> None:
        try:
            self._s3.put_object(Key=key, Body=data, ServerSideEncryption="AES256", **self._where,
                                **({"IfNoneMatch": "*"} if once else {}))
        except Exception as exc:  # noqa: BLE001
            if _code(exc) == "PreconditionFailed":
                raise AlreadyExistsError(key) from exc
            raise


class LocalStore:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def read(self, key: str) -> bytes | None:
        path = self._folder / key
        return path.read_bytes() if path.is_file() else None

    def write(self, key: str, data: bytes, once: bool = False) -> None:
        path = self._folder / key
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb" if once else "wb") as file:
                file.write(data)
        except FileExistsError as exc:
            raise AlreadyExistsError(key) from exc


def _code(exc: Exception) -> str:
    return (getattr(exc, "response", None) or {}).get("Error", {}).get("Code", "")


class Releases:
    """Every record is ``{version, commit, tree, image or site, environment}``."""

    def __init__(self, store: S3Store | LocalStore) -> None:
        self.store = store

    def _get(self, key: str) -> dict | None:
        data = self.store.read(f"releases/{key}.json")
        return json.loads(data) if data else None

    def _put(self, key: str, record: dict, once: bool = False) -> None:
        self.store.write(f"releases/{key}.json", json.dumps(record, indent=2).encode(), once)

    def validated(self, version: str) -> dict | None:
        """The last thing that ended well in release or hotfix as ``version``."""
        return self._get(f"validated/{version}")

    def validated_code(self, tree: str) -> dict | None:
        """What ended well there with exactly this code, whatever its version."""
        return self._get(f"code/{tree}")

    def validate(self, record: dict) -> None:
        self._put(f"code/{record['tree']}", record)
        self._put(f"validated/{record['version']}", record)

    def published(self, version: str) -> dict | None:
        return self._get(f"published/{version}")

    def in_prod(self) -> dict | None:
        return self._get("prod")

    def publish(self, record: dict) -> None:
        try:
            self._put(f"published/{record['version']}", record, once=True)
        except AlreadyExistsError:
            pass  # the same version again: why_not_this_version already compared its commit
        self._put("prod", record)


def releases_of(project_path: Path, region: str = "us-east-1") -> Releases:
    """The records of a project, in the account of the current credentials."""
    from ...config import get_config
    from ...projects import project_slug
    from ...terraform.state_backend import account_id
    from .provider import AWSProvider

    if get_config().state_backend != "remote":
        return Releases(LocalStore(project_path / ".aetherdeploy"))
    account = account_id()
    if account is None:
        raise RuntimeError("AWS did not say which account this is. Check the credentials.")
    where = AWSProvider(region).get_terraform_backend_config("prod", project_slug(project_path), account)
    return Releases(S3Store(where["bucket"], region, account))
