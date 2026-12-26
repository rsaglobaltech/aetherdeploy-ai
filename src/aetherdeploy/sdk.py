"""SDK pública de AetherDeploy — uso programático sin CLI."""
from __future__ import annotations

from pathlib import Path
from typing import Awaitable, Callable
from uuid import uuid4

from .agent.graph import build_graph, make_sqlite_checkpointer
from .agent.state import AetherState
from .environments import validate_environments, validate_provider
from .models import ArchitectureProposal, DeploymentResult, ProjectAnalysis


class AetherDeploy:
    """Cliente programático de AetherDeploy.

    Uso básico::

        agent = AetherDeploy()
        async def my_plan_approval(plans: dict[str, dict]) -> bool:
            print(plans["prod"]["summary"])
            return input("¿Aplicar este plan? (s/n) ") == "s"

        result = await agent.deploy(
            project=".",
            instruction="despliega en producción",
            environments=["prod"],
            on_proposal=my_approval,
            on_plan=my_plan_approval,
        )
        print(result.endpoints)

    En release, hotfix y prod hace falta además ``on_plan``, que aprueba el plan
    exacto. Un despliegue sin ``on_proposal`` no aplica nada, salvo con ``dry_run``::

        async def my_approval(proposal: ArchitectureProposal) -> bool:
            print(f"Propuesta: {proposal.provider} — {proposal.total_estimated_cost}")
            return input("¿Desplegar? (s/n) ") == "s"

        result = await agent.deploy(
            project=".",
            instruction="despliega en producción",
            environments=["prod"],
            on_proposal=my_approval,
            on_plan=my_plan_approval,  # recibe {"prod": {"id", "summary"}}
        )
    """

    def __init__(
        self,
        provider: str = "aws",
        region: str | None = None,
        llm_backend: str = "ollama",
        llm_model: str = "gemma3",
        persist_path: str | Path | None = None,
    ) -> None:
        """Build an AetherDeploy SDK client.

        Parameters
        ----------
        persist_path:
            If provided, agent state is persisted to a SQLite database at this
            path. Survives across process restarts — call :meth:`resume` with
            the saved ``thread_id`` to continue. If ``None`` (default) state is
            held only in memory and lost when the process exits.
        """
        self._provider = provider
        self._region = region
        self._llm_backend = llm_backend
        self._llm_model = llm_model
        checkpointer = make_sqlite_checkpointer(persist_path) if persist_path else None
        self._graph = build_graph(checkpointer=checkpointer)

    async def deploy(
        self,
        project: str = ".",
        instruction: str = "Deploy this project",
        environments: list[str] | None = None,
        dry_run: bool = False,
        on_proposal: Callable[[ArchitectureProposal], Awaitable[bool]] | None = None,
        on_promotion: Callable[[DeploymentResult], Awaitable[bool]] | None = None,
        on_plan: Callable[[dict[str, dict]], Awaitable[bool]] | None = None,
    ) -> DeploymentResult:
        """Despliega el proyecto en los entornos especificados.

        Args:
            project: Ruta al directorio del proyecto.
            instruction: Instrucción en lenguaje natural.
            environments: Obligatorio. Entre los de ``aetherdeploy.environments.ENVIRONMENTS``.
            dry_run: Si True, genera IaC pero no despliega.
            on_proposal: Callback async para aprobación HIL.
                         Si es None, no se aplica nada (salvo en dry_run).
            on_promotion: Callback async que decide si promover de release o hotfix a prod.
                          Si es None, no se promueve.
            on_plan: Callback async que aprueba el plan exacto de release, hotfix o prod.
                     Recibe ``{entorno: {"id", "summary"}}``. Si es None, no se aplica.

        Raises:
            ValueError: si falta el entorno, o el entorno o el proveedor no son válidos.
        """
        envs = validate_environments(environments)
        validate_provider(self._provider)
        config = {"configurable": {"thread_id": str(uuid4())}}

        initial_state: AetherState = {
            "user_message": instruction,
            "project_path": project,
            "github_url": None,
            "target_environments": envs,
            "preferred_provider": self._provider,
            "dry_run": dry_run,
            "messages": [{"role": "user", "content": instruction}],
            "current_step": "start",
            "errors": [],
            "terraform_configs": {},
            "docker_compose": None,
            "project_analysis": None,
            "architecture_proposal": None,
            "deployment_result": None,
            "user_approved": None,
            "user_modifications": None,
        }

        async for _ in self._graph.astream(initial_state, config):
            pass

        while self._graph.get_state(config).next:
            snapshot = self._graph.get_state(config)
            if "promotion" in snapshot.next:
                promoted = bool(on_promotion and await on_promotion(snapshot.values["deployment_result"]))
                self._graph.update_state(config, {"promoted_to_prod": promoted})
            elif "plan_approval" in snapshot.next:
                accepted = bool(on_plan and await on_plan(snapshot.values["plans"]))
                self._graph.update_state(config, {"plan_approved": accepted})
            else:
                proposal = snapshot.values.get("architecture_proposal")
                approved = bool(await on_proposal(proposal)) if on_proposal else dry_run
                self._graph.update_state(config, {"user_approved": approved, "user_modifications": None})
            async for _ in self._graph.astream(None, config):
                pass

        final = self._graph.get_state(config).values
        result = final.get("deployment_result")
        return result or DeploymentResult(success=False)

    async def analyze(self, project: str = ".") -> ProjectAnalysis:
        """Analiza el proyecto sin desplegar."""
        config = {"configurable": {"thread_id": str(uuid4())}}
        initial_state: AetherState = {
            "user_message": "analyze",
            "requested_action": "analyze",
            "project_path": project,
            "github_url": None,
            "target_environments": [],
            "preferred_provider": self._provider,
            "dry_run": True,
            "messages": [],
            "current_step": "start",
            "errors": [],
            "terraform_configs": {},
            "docker_compose": None,
            "project_analysis": None,
            "architecture_proposal": None,
            "deployment_result": None,
            "user_approved": None,
            "user_modifications": None,
        }

        # Solo ejecutar hasta el nodo analysis (antes del interrupt)
        async for _ in self._graph.astream(initial_state, config):
            state = self._graph.get_state(config).values
            if state.get("current_step") == "analysis_done":
                break

        final = self._graph.get_state(config).values
        analysis = final.get("project_analysis")
        if analysis is None:
            from .models import ProjectAnalysis as PA
            return PA(primary_language="unknown")
        return analysis

    async def destroy(
        self,
        project: str = ".",
        *,
        environment: str,
        confirm: Callable[[str], Awaitable[str]] | None = None,
    ) -> None:
        """Destruye la infraestructura de un entorno.

        ``confirm`` recibe el nombre del entorno y devuelve lo que la persona
        escribió. Solo se destruye si es exactamente ese nombre.
        """
        from .agent.nodes.execution import _destroy_environments

        validate_environments([environment])
        typed = await confirm(environment) if confirm else ""
        outcome = await _destroy_environments(
            Path(project), [environment], {"destroy_confirmations": {environment: typed}}
        )
        if not outcome["deployment_result"].success:
            raise RuntimeError(f"No se destruyó: {'; '.join(outcome['errors'])}")
