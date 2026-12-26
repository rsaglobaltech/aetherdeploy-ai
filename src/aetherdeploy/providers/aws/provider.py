from __future__ import annotations

from ...models import (
    ApplicationTopology,
    ArchitectureProposal,
    EnvironmentConfig,
    ProjectAnalysis,
    ProposalMetadata,
    ServiceRecommendation,
    PROFILE_NANO, PROFILE_MICRO, PROFILE_SMALL,
    PROFILE_STANDARD, PROFILE_LARGE, PROFILE_ENTERPRISE,
)
from ...environments import MIRRORS
from ..base import CloudProvider
from .services import COMPUTE_MATRIX, MONITORING, NETWORKING, REPLICATED_CACHE, STORAGE_MATRIX, cost_range, find_option


class AWSProvider(CloudProvider):
    """AWS Provider — selects services using decision matrices."""

    def __init__(self, region: str = "us-east-1") -> None:
        self.region = region

    def recommend_architecture(
        self,
        analysis: ProjectAnalysis,
        environments: list[str],
        topology: ApplicationTopology | None = None,
    ) -> ArchitectureProposal:
        if topology is not None:
            proposal = self._propose_for_profile(topology, environments)
        else:
            proposal = self._propose_legacy(analysis, environments)
        return self._priced(proposal)

    @staticmethod
    def _priced(proposal: ArchitectureProposal) -> ArchitectureProposal:
        """Fills every cost from the catalog, the only place that holds them."""
        if any(env == "prod" or env in MIRRORS for env in proposal.environments):
            proposal.services.append(ServiceRecommendation(
                service_name=MONITORING, purpose="monitoring", terraform_resource="aws_cloudwatch_dashboard",
                justification="Tells you when prod fails, and shows how it is"))
        low = high = 0
        for service in proposal.services:
            option = find_option(service.purpose, service.service_name)
            if option is None:
                raise ValueError(f"'{service.service_name}' has no cost in the AWS catalog")
            service.estimated_monthly_cost = cost_range(option)
            low, high = low + option["cost_low"], high + option["cost_high"]
        proposal.total_estimated_cost = f"~${low}-{high}/month"
        if proposal.metadata:
            proposal.metadata.cost_low_usd, proposal.metadata.cost_high_usd = low, high
        return proposal

    def _propose_legacy(
        self, analysis: ProjectAnalysis, environments: list[str]
    ) -> ArchitectureProposal:
        services: list[ServiceRecommendation] = []

        # 1 — Compute
        compute = self._select_compute(analysis)
        services.append(ServiceRecommendation(
            service_name=compute["service"],
            purpose="compute",
            justification=compute["justification"],
            terraform_resource=compute["resource"],
        ))

        # 2 — Networking
        services.append(ServiceRecommendation(
            service_name=NETWORKING["service"],
            purpose="networking",
            justification=NETWORKING["justification"],
            terraform_resource=NETWORKING["resource"],
        ))

        # 3 — Database
        if "has-database" in analysis.infrastructure_hints:
            db = STORAGE_MATRIX["has-database"]
            services.append(ServiceRecommendation(
                service_name=db["service"],
                purpose="database",
                justification=db["justification"],
                terraform_resource=db["resource"],
            ))

        # 4 — Cache
        if "has-cache" in analysis.infrastructure_hints:
            cache = STORAGE_MATRIX["has-cache"]
            services.append(ServiceRecommendation(
                service_name=cache["service"],
                purpose="cache",
                justification=cache["justification"],
                terraform_resource=cache["resource"],
            ))

        return ArchitectureProposal(
            provider="aws",
            region=self.region,
            services=services,
            security_notes=[
                "IAM roles with minimum privilege per service",
                "Secrets Manager for credentials (no plaintext environment variables)",
                "Restrictive Security Groups — only necessary ports exposed",
                "HTTPS on CloudFront; the balancer has no public address",
            ],
            scalability_notes=[
                "ECS Service auto-scaling based on CPU and memory",
                "Aurora Serverless scales between 0.5 and 16 ACU",
            ],
            environments={
                env: EnvironmentConfig(
                    name=env,
                    strategy="docker" if env == "local" else "ephemeral" if env == "feature" else "terraform",
                )
                for env in environments
            },
        )

    # ------------------------------------------------------------------
    # Profile-aware path (used when ApplicationTopology is available)
    # ------------------------------------------------------------------

    def _propose_for_profile(
        self, topology: ApplicationTopology, environments: list[str]
    ) -> ArchitectureProposal:
        profile = topology.profile
        if profile == PROFILE_NANO:
            return self._propose_static_site(topology, environments)
        if profile == PROFILE_MICRO:
            return self._propose_ecs_stateless(topology, environments)
        if profile == PROFILE_SMALL:
            return self._propose_ecs_with_db(topology, environments)
        if profile == PROFILE_STANDARD:
            return self._propose_ecs_standard(topology, environments)
        if profile in (PROFILE_LARGE, PROFILE_ENTERPRISE):
            return self._propose_ecs_multi_service(topology, environments)
        # Unknown profile — fall back to legacy with derived analysis
        return self._propose_legacy(topology.as_project_analysis(), environments)

    def _make_envs(self, environments: list[str]) -> dict[str, EnvironmentConfig]:
        return {
            env: EnvironmentConfig(
                name=env,
                strategy="docker" if env == "local" else "ephemeral" if env == "feature" else "terraform",
            )
            for env in environments
        }

    def _make_metadata(
        self,
        profile: str,
        deploy_time: str,
        confidence: float = 0.9,
    ) -> ProposalMetadata:
        return ProposalMetadata(
            profile=profile,
            confidence=confidence,
            deploy_time_estimate=deploy_time,
            cost_low_usd=0,  # filled by _priced
            cost_high_usd=0,
        )

    def _propose_static_site(
        self, topology: ApplicationTopology, environments: list[str]
    ) -> ArchitectureProposal:
        services = [
            ServiceRecommendation(
                service_name="S3 + CloudFront",
                purpose="hosting",
                justification="Static site: S3 for files + CloudFront global CDN",
                terraform_resource="aws_s3_bucket",
            ),
        ]
        return ArchitectureProposal(
            provider="aws",
            region=self.region,
            services=services,
            security_notes=["Private S3 bucket with access only via CloudFront OAC"],
            scalability_notes=["CloudFront scales globally without additional configuration"],
            environments=self._make_envs(environments),
            metadata=self._make_metadata(PROFILE_NANO, "2–3 min"),
            cloud_mappings={"is-frontend-only": "S3 + CloudFront"},
        )

    def _propose_ecs_stateless(
        self, topology: ApplicationTopology, environments: list[str]
    ) -> ArchitectureProposal:
        services = [
            ServiceRecommendation(
                service_name="ECS Fargate",
                purpose="compute",
                justification="Stateless container service: Fargate with VPC and ALB, no EC2 management",
                terraform_resource="aws_ecs_cluster",
            ),
            ServiceRecommendation(
                service_name="CloudFront + ALB",
                purpose="networking",
                justification="HTTPS address on CloudFront; the balancer has no public address",
                terraform_resource="aws_vpc",
            ),
        ]
        return ArchitectureProposal(
            provider="aws",
            region=self.region,
            services=services,
            security_notes=[
                "Minimum IAM execution role for ECS tasks",
                "HTTPS on CloudFront; the balancer has no public address",
            ],
            scalability_notes=[
                "Two copies of the application in prod, one elsewhere",
            ],
            environments=self._make_envs(environments),
            metadata=self._make_metadata(PROFILE_MICRO, "15–30 min"),
            cloud_mappings={"api-only": "ECS Fargate"},
        )

    def _propose_ecs_with_db(
        self, topology: ApplicationTopology, environments: list[str]
    ) -> ArchitectureProposal:
        hints = set(topology.all_hints)
        services = [
            ServiceRecommendation(
                service_name="ECS Fargate",
                purpose="compute",
                justification="Container service with VPC access to Aurora and Secrets Manager",
                terraform_resource="aws_ecs_cluster",
            ),
            ServiceRecommendation(
                service_name="CloudFront + ALB",
                purpose="networking",
                justification="HTTPS address on CloudFront; balancer and database in private subnets",
                terraform_resource="aws_vpc",
            ),
            ServiceRecommendation(
                service_name="RDS Aurora Serverless v2",
                purpose="database",
                justification="PostgreSQL that scales with the load, in private subnets",
                terraform_resource="aws_rds_cluster",
            ),
            ServiceRecommendation(
                service_name="Secrets Manager",
                purpose="secrets",
                justification="Database credentials, given to the application when it starts",
                terraform_resource="aws_secretsmanager_secret",
            ),
        ]
        if "has-cache" in hints:
            services.append(ServiceRecommendation(
                service_name="ElastiCache Redis",
                purpose="cache",
                justification="Redis cache detected in the project",
                terraform_resource="aws_elasticache_replication_group",
            ))
        return ArchitectureProposal(
            provider="aws",
            region=self.region,
            services=services,
            security_notes=[
                "IAM execution role with minimum privilege for ECS tasks",
                "Secrets Manager for DB credentials — injected at runtime",
                "Aurora in private subnets — no direct internet access",
            ],
            scalability_notes=[
                "Two copies of the application in prod, one elsewhere",
                "Aurora Serverless v2 scales between 0.5 and 8 ACU",
            ],
            environments=self._make_envs(environments),
            metadata=self._make_metadata(PROFILE_SMALL, "15–30 min"),
            cloud_mappings={"has-database": "RDS Aurora Serverless v2", "api-only": "ECS Fargate"},
        )

    def _propose_ecs_standard(
        self, topology: ApplicationTopology, environments: list[str]
    ) -> ArchitectureProposal:
        hints = set(topology.all_hints)
        services = [
            ServiceRecommendation(
                service_name="ECS Fargate",
                purpose="compute",
                justification="Container service that scales with its load",
                terraform_resource="aws_ecs_cluster",
            ),
            ServiceRecommendation(
                service_name="CloudFront + ALB + NAT",
                purpose="networking",
                justification="HTTPS address on CloudFront; balancer, application and data in private subnets",
                terraform_resource="aws_vpc",
            ),
        ]
        if "has-database" in hints:
            services.append(ServiceRecommendation(
                service_name="RDS Aurora Serverless v2",
                purpose="database",
                justification="Relational database managed with auto-scaling",
                terraform_resource="aws_rds_cluster",
            ))
        if "has-cache" in hints:
            services.append(ServiceRecommendation(
                service_name="ElastiCache Redis",
                purpose="cache",
                justification="Redis cache detected in the project",
                terraform_resource="aws_elasticache_replication_group",
            ))
        if "has-queue" in hints:
            services.append(ServiceRecommendation(
                service_name="SQS",
                purpose="queue",
                justification="Queue for background work",
                terraform_resource="aws_sqs_queue",
            ))
        return ArchitectureProposal(
            provider="aws",
            region=self.region,
            services=services,
            security_notes=[
                "IAM roles with minimum privilege per task ECS",
                "Secrets Manager for credentials",
                "HTTPS on CloudFront; the balancer has no public address",
            ],
            scalability_notes=[
                "ECS Service auto-scaling by CPU and memory",
                "ALB distributes traffic between replicas",
                "Aurora Serverless scales automatically",
            ],
            environments=self._make_envs(environments),
            metadata=self._make_metadata(PROFILE_STANDARD, "15–30 min"),
            cloud_mappings={"multi-service": "ECS Fargate", "has-database": "RDS Aurora"},
        )

    def _propose_ecs_multi_service(
        self, topology: ApplicationTopology, environments: list[str]
    ) -> ArchitectureProposal:
        hints = set(topology.all_hints)
        is_enterprise = topology.profile == PROFILE_ENTERPRISE
        services = [
            ServiceRecommendation(
                service_name="ECS Fargate",
                purpose="compute",
                justification="Container service that scales with its load, two copies in prod",
                terraform_resource="aws_ecs_cluster",
            ),
            ServiceRecommendation(
                service_name="CloudFront + ALB + NAT",
                purpose="networking",
                justification="HTTPS address on CloudFront; private subnets with one NAT per zone",
                terraform_resource="aws_vpc",
            ),
        ]
        if "has-database" in hints:
            services.append(ServiceRecommendation(
                service_name="RDS Aurora Serverless v2",
                purpose="database",
                justification="Relational database managed",
                terraform_resource="aws_rds_cluster",
            ))
        if "has-cache" in hints:
            services.append(ServiceRecommendation(
                service_name=REPLICATED_CACHE,
                purpose="cache",
                justification="Distributed cache for sessions and intermediate results",
                terraform_resource="aws_elasticache_replication_group",
            ))
        if "has-queue" in hints:
            services.append(ServiceRecommendation(
                service_name="SQS",
                purpose="queue",
                justification="Queue for background work",
                terraform_resource="aws_sqs_queue",
            ))
        if is_enterprise and "has-payment" in hints:
            services.append(ServiceRecommendation(
                service_name="WAF + Shield Standard",
                purpose="security",
                justification="WAF mandatory for projects with payment processing (PCI-DSS)",
                terraform_resource="aws_wafv2_web_acl",
            ))
        security_notes = [
            "IAM roles with minimum privilege per task ECS",
            "Secrets Manager for all credentials",
            "Private subnets for DB and cache — no direct internet access",
        ]
        if is_enterprise:
            security_notes.append("WAF active — AWS's common rules enabled")
        return ArchitectureProposal(
            provider="aws",
            region=self.region,
            services=services,
            security_notes=security_notes,
            scalability_notes=[
                "ECS Service auto-scaling by CPU and memory",
                "Aurora Serverless v2 scales between 0.5 and 128 ACU",
            ],
            environments=self._make_envs(environments),
            metadata=self._make_metadata(
                topology.profile,
                "15–30 min",
                confidence=0.85,
            ),
            cloud_mappings={
                "has-service-discovery": "ECS Service Connect",
                "has-payment": "WAF + Shield",
                "multi-service": "ECS Fargate multi-task",
            },
        )

    def get_terraform_backend_config(self, env: str, project_name: str, account: str = "") -> dict:
        """Where the state of an environment lives. S3 names are global: the account makes them unique."""
        return {
            "backend": "s3",
            "bucket": f"{project_name[:40].rstrip('-')}-tfstate-{account}",
            "key": f"{env}/terraform.tfstate",
            "region": self.region,
            "encrypt": True,
        }

    def verify_credentials(self) -> bool:
        try:
            import boto3
            boto3.Session().client("sts").get_caller_identity()
            return True
        except Exception:
            return False

    def _select_compute(self, analysis: ProjectAnalysis) -> dict:
        hints = set(analysis.infrastructure_hints)
        arch = analysis.architecture

        # Busca la mejor coincidencia en la matriz
        for (matrix_arch, *matrix_hints), service in COMPUTE_MATRIX.items():
            if arch == matrix_arch and set(matrix_hints).intersection(hints):
                return service

        # Fallback: la primera entrada que coincida en arquitectura
        for (matrix_arch, *_), service in COMPUTE_MATRIX.items():
            if arch == matrix_arch:
                return service

        # Default seguro
        return COMPUTE_MATRIX[("monolith", "api-only")]
