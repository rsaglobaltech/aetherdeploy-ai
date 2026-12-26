"""Estado del grafo LangGraph y reexportaciones de modelos."""
from __future__ import annotations

from typing import TypedDict

# Reexporta los modelos desde el módulo central (sin imports circulares)
from ..models import (  # noqa: F401
    ApplicationTopology,
    ArchitectureProposal,
    DeploymentResult,
    EnvironmentConfig,
    LanguageAnalysis,
    ProjectAnalysis,
    ServiceRecommendation,
)


class AetherState(TypedDict, total=False):
    # Input del usuario
    user_message: str
    project_path: str | None
    github_url: str | None
    target_environments: list[str]
    preferred_provider: str | None
    dry_run: bool
    requested_action: str | None  # "init" | "plan" | "deploy"

    # Resultados del análisis
    project_analysis: ProjectAnalysis | None

    # Topología completa del proyecto (nuevo — None si se usa fast path legacy)
    application_topology: ApplicationTopology | None

    # Propuesta de arquitectura
    architecture_proposal: ArchitectureProposal | None

    # HIL — confirmación del usuario
    user_approved: bool | None
    user_modifications: str | None

    # Generación IaC
    terraform_configs: dict[str, str]
    docker_compose: str | None

    # Build de imagen (MEJORAS.md §2.1) — por entorno
    image_builds: dict[str, dict]

    # Versión que recibe cada entorno: release, hotfix y prod (aetherdeploy.versions.Version)
    versions: dict

    # Resultado de policy gates (MEJORAS.md §3.2) — por entorno
    policy_results: dict[str, dict]

    # Estimación de coste Infracost (MEJORAS.md §3.1) — por entorno
    cost_results: dict[str, dict]

    # Secrets de aplicación detectados + IaC generado (MEJORAS.md §3.3)
    secrets_results: dict[str, dict]

    # Pre-flight quotas + IAM (MEJORAS.md §3.4)
    preflight_results: dict[str, dict]

    # Resultado de migraciones DB (MEJORAS.md §2.2) — por entorno
    migration_results: dict[str, dict]
    # Targets de ECS para correr las migraciones — opcional; lo provee la CLI
    migration_targets: dict[str, dict]

    # Plan de release, hotfix y prod, por entorno: {"id", "summary"}. Solo se
    # aplica el que está en approved_plans, {entorno: id}
    plans: dict[str, dict]
    plan_approved: bool | None
    plan_only: bool
    approved_plans: dict[str, str]

    # Lo que la persona debe saber o hacer después de validar o publicar
    notes: list[str]

    # Ejecución
    deployment_result: DeploymentResult | None

    # Nombre escrito por la persona para destruir cada entorno (REQ-002)
    destroy_confirmations: dict[str, str]
    # Rama de un pull request cerrado: destruye su entorno feature sin preguntar
    closed_branch: str | None
    # Rama release/X.Y.Z cuyo integration se destruye, si no es la del proyecto
    destroy_branch: str | None

    # Promoción a producción (segundo HIL, tras entorno feature)
    promoted_to_prod: bool | None          # None = sin respuesta, True/False = decisión del usuario

    # Conversación y estado interno
    messages: list[dict]
    current_step: str
    errors: list[str]
