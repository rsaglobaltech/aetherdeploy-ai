from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import jinja2

from ..environments import MIRRORS
from ..models import ArchitectureProposal
from ..providers.aws.services import REPLICATED_CACHE
from ..secrets.detector import SecretSpec

_TEMPLATES_DIR = Path(__file__).parent / "templates"

# Maps profile values to template tier subdirectory names
_PROFILE_TO_TIER: dict[str, str] = {
    "nano":       "nano",
    "micro":      "micro",
    "small":      "small",
    "standard":   "standard",
    "large":      "large",
    "enterprise": "large",   # enterprise uses the large template (adds WAF via has_service)
}


@dataclass(frozen=True)
class AppRuntime:
    """What the infrastructure has to know about the application."""

    port: int = 8080
    health_path: str = "/"


def missing_services(proposal: ArchitectureProposal, main_tf: str, env: str = "prod") -> list[str]:
    """Proposed resources that the generated Terraform would not create."""
    watched = env == "prod" or env in MIRRORS
    created = set(re.findall(r'^resource "(\w+)"', main_tf, re.MULTILINE))
    if 'module "vpc"' in main_tf:
        created.add("aws_vpc")
    return [s.terraform_resource for s in proposal.services
            if (watched or s.purpose != "monitoring") and s.terraform_resource and s.terraform_resource not in created]


class TerraformGenerator:
    """Genera ficheros HCL a partir de una ArchitectureProposal usando Jinja2.

    El LLM decide QUÉ servicios usar (a través del provider).
    Jinja2 genera el HCL de forma determinista y verificable.
    """

    def __init__(self) -> None:
        self._env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(_TEMPLATES_DIR)),
            undefined=jinja2.StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def generate(
        self,
        proposal: ArchitectureProposal,
        project_name: str,
        environment: str = "prod",
        backend_config: dict | None = None,
        app: AppRuntime = AppRuntime(),
        label: str | None = None,
        app_secrets: list[SecretSpec] | None = None,
        copy_of: str | None = None,
        permissions_boundary: str | None = None,
    ) -> dict[str, str]:
        """Retorna {filename: hcl_content} para todos los ficheros a escribir.

        ``app_secrets`` son las claves externas que recibe la aplicación;
        ``copy_of``, la base de datos de prod que copian release y hotfix;
        ``permissions_boundary``, lo más que pueden hacer sus roles de AWS.
        """
        service_names = {svc.purpose for svc in proposal.services}
        compute_svc = next((s for s in proposal.services if s.purpose == "compute"), None)

        ctx = {
            "proposal": proposal,
            "project_name": project_name,
            "environment": environment,
            "label": label or environment,
            "like_prod": environment == "prod" or environment in MIRRORS,
            "mirror": environment in MIRRORS,
            "copy_of": copy_of,
            "permissions_boundary": permissions_boundary,
            "app_secrets": app_secrets or [],
            "secrets_version": int(datetime.now(timezone.utc).timestamp()),
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "backend": backend_config,
            "app": app,
            "exposed_port": app.port,  # GCP and Azure templates
            "compute_resource": compute_svc.terraform_resource if compute_svc else "",
            "has_service": lambda purpose: purpose in service_names,
            "replicated_cache": any(s.service_name == REPLICATED_CACHE for s in proposal.services),
        }

        # Determine which template to use based on metadata profile
        template_name = self._resolve_template(proposal)
        try:
            template = self._env.get_template(template_name)
        except jinja2.TemplateNotFound:
            # Graceful fallback to the standard template
            fallback = f"{proposal.provider}/main.tf.j2"
            try:
                template = self._env.get_template(fallback)
            except jinja2.TemplateNotFound:
                raise ValueError(f"No hay template para el proveedor '{proposal.provider}'")

        main_tf = template.render(**ctx)

        return {
            "main.tf": main_tf,
            ".terraform-version": "1.11.0\n",
        }

    def generate_for_destroy(self, project_name: str, label: str, region: str, backend_config: dict | None) -> str:
        """What Terraform needs to destroy an environment from its state alone."""
        return self._env.get_template("aws/destroy.tf.j2").render(
            project_name=project_name, label=label, region=region, backend=backend_config)

    def _resolve_template(self, proposal: ArchitectureProposal) -> str:
        """Returns the template path to use for this proposal."""
        profile = proposal.metadata.profile if proposal.metadata else None
        if profile is not None:
            tier = _PROFILE_TO_TIER.get(profile)
            if tier:
                tiered_path = f"{proposal.provider}/tiers/{tier}/main.tf.j2"
                # Check that the tiered template file actually exists
                full_path = _TEMPLATES_DIR / proposal.provider / "tiers" / tier / "main.tf.j2"
                if full_path.exists():
                    return tiered_path
        # No metadata or no matching tier — fall back to legacy provider template
        return f"{proposal.provider}/main.tf.j2"

    def write(
        self,
        configs: dict[str, str],
        output_dir: Path,
    ) -> None:
        """Escribe los ficheros generados en output_dir."""
        output_dir.mkdir(parents=True, exist_ok=True)
        for filename, content in configs.items():
            (output_dir / filename).write_text(content, encoding="utf-8")
