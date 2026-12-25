"""Which version of an application is running in ECS."""
from __future__ import annotations

from typing import Any


def _client(region: str) -> Any:
    try:
        import boto3  # type: ignore[import]
    except ImportError as exc:
        raise RuntimeError("boto3 is required. Install with `pip install aetherdeploy[aws]`.") from exc
    return boto3.client("ecs", region_name=region)


def running_version(name: str, region: str, client: Any = None) -> str | None:
    """The image of the service ``name`` in the cluster ``name``, or None when
    no copy of its current version is running."""
    client = client or _client(region)
    services = client.describe_services(cluster=name, services=[name])["services"]
    current = next((d for s in services if s["status"] == "ACTIVE"
                    for d in s["deployments"] if d["status"] == "PRIMARY"), None)
    if not current or not current["runningCount"] or current.get("rolloutState") == "FAILED":
        return None
    task = client.describe_task_definition(taskDefinition=current["taskDefinition"])["taskDefinition"]
    return task["containerDefinitions"][0]["image"]
