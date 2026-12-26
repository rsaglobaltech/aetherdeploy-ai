"""AWS service selection matrices and AI-optimizable alternatives catalog.

Architecture
------------
Service selection has two layers:

1. **Matrix baseline** (deterministic)
   COMPUTE_MATRIX / STORAGE_MATRIX / NETWORKING select the default service
   for each purpose based on project architecture and detected hints.  These run
   instantly with no LLM dependency.

2. **Alternatives catalog** (AI-optimizable)
   SERVICE_ALTERNATIVES maps each purpose to an ordered list of ServiceOption
   entries, sorted cheapest-first.  The LLM receives this catalog and the
   project's detected hints, then returns service_overrides to replace the
   matrix-default with the cheapest valid option.

   Validity rules applied by the LLM:
   - An option is EXCLUDED if any hint in its ``excludes`` list is present.
   - An option is EXCLUDED if its ``requires`` list is non-empty and none of
     those hints are present in the project.
   - Among valid options, the LLM selects the one with the lowest ``cost_high``.

Costs live only here: the proposal shows the figures of the catalog, never the
ones an LLM writes.

Adding a new alternative
------------------------
1. Add a ServiceOption dict to the relevant list in SERVICE_ALTERNATIVES.
2. Ensure the ``resource`` matches a Terraform resource type handled by at
   least one template (or add the template support first).
3. Set ``cost_low`` / ``cost_high`` to realistic USD/month bounds.
4. Populate ``requires`` / ``excludes`` to prevent the option from being
   chosen for incompatible projects.
"""
from __future__ import annotations

from typing import TypedDict


# ---------------------------------------------------------------------------
# Typed definitions
# ---------------------------------------------------------------------------

class ServiceMatrix(TypedDict, total=False):
    """Single entry in a deterministic selection matrix."""
    service: str
    resource: str
    justification: str


class ServiceOption(TypedDict):
    """One selectable alternative inside SERVICE_ALTERNATIVES.

    Attributes
    ----------
    service:
        Human-readable name shown in the ProposalPanel and summary.
    resource:
        Terraform resource type used by the Jinja2 templates (e.g.
        ``"aws_ecs_cluster"``).  Must match a ``compute_resource`` check in
        the relevant template.
    justification:
        One-line explanation of when/why this option is best.  The LLM
        enriches this before presenting it to the user.
    cost_low / cost_high:
        Estimated monthly USD bounds.  Used by the LLM to rank options and
        compute the ``saving_vs_default`` field.
    requires:
        Project hint keys that MUST appear for this option to be valid.
        Empty list means no prerequisite.
    excludes:
        Project hint keys that FORBID this option.  If any of these hints
        is detected in the project, this option is skipped.
    """
    service: str
    resource: str
    justification: str
    cost_low: int
    cost_high: int
    requires: list[str]
    excludes: list[str]


# ---------------------------------------------------------------------------
# Matrix-based defaults (fast, deterministic, no LLM)
# ---------------------------------------------------------------------------

COMPUTE_MATRIX: dict[tuple, ServiceMatrix] = {
    ("monolith", "api-only"): {
        "service": "ECS Fargate",
        "resource": "aws_ecs_cluster",
        "justification": "Serverless containers without EC2 management, ideal for stateless APIs",
    },
    ("monolith", "fullstack"): {
        "service": "ECS Fargate",
        "resource": "aws_ecs_cluster",
        "justification": "Serverless containers for a full web application",
    },
    ("monolith", "has-worker"): {
        "service": "ECS Fargate",
        "resource": "aws_ecs_cluster",
        "justification": "Serverless containers for an application with background work",
    },
    ("microservices", "multi-service"): {
        "service": "ECS Fargate",
        "resource": "aws_ecs_cluster",
        "justification": "Native container orchestration",
    },
}

STORAGE_MATRIX: dict[str, ServiceMatrix] = {
    "has-database": {
        "service": "RDS Aurora Serverless v2",
        "resource": "aws_rds_cluster",
        "justification": "Managed database with auto-scaling, compatible with PostgreSQL/MySQL",
    },
    "has-cache": {
        "service": "ElastiCache Redis",
        "resource": "aws_elasticache_replication_group",
        "justification": "Managed in-memory cache with low latency",
    },
    "static-assets": {
        "service": "S3 + CloudFront",
        "resource": "aws_s3_bucket",
        "justification": "Object storage with global CDN and edge caching",
    },
}

NETWORKING: ServiceMatrix = {
    "service": "CloudFront + ALB + NAT",
    "resource": "aws_vpc",
    "justification": "HTTPS address on CloudFront; balancer, application and data in private subnets",
}


# ---------------------------------------------------------------------------
# Alternatives catalog — the LLM chooses from these to minimize cost
# ---------------------------------------------------------------------------
# Each list is ordered cheapest-first so the LLM's default tie-breaker is
# natural: pick the first option that passes requires/excludes validation.
#
# cost_low / cost_high are in USD/month and deliberately conservative:
# real costs depend on traffic, storage, and region.  They are used for
# relative comparisons and user-facing estimates only.
# Only what a template creates belongs here: a service without a template
# cannot be offered, and tests/cloud/test_req_018_proposal.py checks it.

# Same resource as the small one: its name is what gives it a second node in prod.
REPLICATED_CACHE = "ElastiCache Redis (replicated)"

SERVICE_ALTERNATIVES: dict[str, list[ServiceOption]] = {
    "compute": [
        {
            "service": "ECS Fargate",
            "resource": "aws_ecs_cluster",
            "justification": "Serverless containers for APIs, web applications and long-running processes",
            "cost_low": 20,
            "cost_high": 120,
            "requires": [],
            "excludes": [],
        },
    ],
    "database": [
        {
            "service": "RDS Aurora Serverless v2",
            "resource": "aws_rds_cluster",
            "justification": "PostgreSQL that scales with the load, in private subnets",
            "cost_low": 45,
            "cost_high": 400,
            "requires": ["has-database"],
            "excludes": [],
        },
    ],
    "cache": [
        {
            "service": "ElastiCache Redis",
            "resource": "aws_elasticache_replication_group",
            "justification": "One small encrypted Redis node; predictable cost",
            "cost_low": 12,
            "cost_high": 80,
            "requires": ["has-cache"],
            "excludes": [],
        },
        {
            "service": REPLICATED_CACHE,
            "resource": "aws_elasticache_replication_group",
            "justification": "Encrypted Redis; in prod, a second node takes over if the first fails",
            "cost_low": 12,
            "cost_high": 330,
            "requires": ["has-cache"],
            "excludes": [],
        },
    ],
    "networking": [
        {
            "service": "CloudFront + ALB",
            "resource": "aws_vpc",
            "justification": "HTTPS address on CloudFront; the balancer has no public address",
            "cost_low": 16,
            "cost_high": 60,
            "requires": [],
            "excludes": [],
        },
    ],
    "queue": [
        {
            "service": "SQS",
            "resource": "aws_sqs_queue",
            "justification": "Pay-per-message queue, with another one for messages that fail",
            "cost_low": 0,
            "cost_high": 20,
            "requires": ["has-queue"],
            "excludes": [],
        },
    ],
    "security": [
        {
            "service": "WAF + Shield Standard",
            "resource": "aws_wafv2_web_acl",
            "justification": "Web application firewall with AWS's common rules",
            "cost_low": 20,
            "cost_high": 60,
            "requires": ["has-payment"],
            "excludes": [],
        },
    ],
}

MONITORING = "CloudWatch alarms and dashboard"

# Parts of a proposal that nobody chooses: the profile brings them.
FIXED_SERVICES: dict[str, list[ServiceOption]] = {
    "hosting": [
        {
            "service": "S3 + CloudFront",
            "resource": "aws_s3_bucket",
            "justification": "Files in S3, served over HTTPS by CloudFront",
            "cost_low": 1,
            "cost_high": 10,
            "requires": [],
            "excludes": [],
        },
    ],
    "networking": [
        {
            "service": "CloudFront + ALB + NAT",
            "resource": "aws_vpc",
            "justification": "As above, with the application in private subnets that reach the internet through NAT",
            "cost_low": 50,
            "cost_high": 150,
            "requires": [],
            "excludes": [],
        },
    ],
    "monitoring": [
        {
            "service": MONITORING,
            "resource": "aws_cloudwatch_dashboard",
            "justification": "Alarms, their emails and one dashboard. AWS gives 10 alarms and 3 dashboards for free",
            "cost_low": 0,
            "cost_high": 5,
            "requires": [],
            "excludes": [],
        },
    ],
    "secrets": [
        {
            "service": "Secrets Manager",
            "resource": "aws_secretsmanager_secret",
            "justification": "Database credentials, given to the application when it starts",
            "cost_low": 1,
            "cost_high": 5,
            "requires": [],
            "excludes": [],
        },
    ],
}


def find_option(purpose: str, service: str) -> ServiceOption | None:
    """The catalog entry of a service, whether or not it can be chosen."""
    options = [*SERVICE_ALTERNATIVES.get(purpose, []), *FIXED_SERVICES.get(purpose, [])]
    return next((option for option in options if option["service"] == service), None)


def cost_range(option: ServiceOption) -> str:
    return f"~${option['cost_low']}-{option['cost_high']}"
