"""What release and hotfix need to know from AWS to mirror prod, and to disappear."""
from __future__ import annotations

from typing import Any


def _client(name: str, region: str) -> Any:
    import boto3  # type: ignore[import]
    return boto3.client(name, region_name=region)


def database_exists(name: str, region: str) -> bool:
    try:
        _client("rds", region).describe_db_clusters(DBClusterIdentifier=name)
        return True
    except Exception as exc:  # noqa: BLE001 — only "it is not there" is an answer
        if (getattr(exc, "response", None) or {}).get("Error", {}).get("Code") == "DBClusterNotFoundFault":
            return False
        raise


def remove_protection(name: str, region: str, resources: list[str]) -> None:
    """Same as Terraform does from the machine that deployed it, for one that did not."""
    if "aws_rds_cluster.main" in resources:
        _client("rds", region).modify_db_cluster(
            DBClusterIdentifier=name, DeletionProtection=False, ApplyImmediately=True)
    if "aws_lb.main" in resources:
        balancers = _client("elbv2", region)
        for balancer in balancers.describe_load_balancers(Names=[name])["LoadBalancers"]:
            balancers.modify_load_balancer_attributes(
                LoadBalancerArn=balancer["LoadBalancerArn"],
                Attributes=[{"Key": "deletion_protection.enabled", "Value": "false"}])
