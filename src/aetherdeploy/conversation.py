"""The conversation behind the terminal interface.

Reads one JSON command per line and emits JSON events. It only collects what a
request needs (project, environment, approval, credentials) and shows results.
Every plan and deployment runs through the agent graph, which owns the
controls, and every destroy through ``_destroy_environments``.
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from uuid import uuid4

from .agent.context import _emitter_var
from .agent.graph import build_graph
from .agent.nodes.execution import _destroy_environments, check_prod_credentials
from .agent.state import AetherState
from .agent.tools.github import GitHubTool
from .cli_credentials import (
    ALLOWED_CREDENTIAL_KEYS,
    check_credentials_for_envs,
    credential_fields_for,
    validate_provider_credentials,
    validate_required_credentials,
)
from .cli_nlu import (
    detect_environments,
    detect_provider,
    detect_unknown_environment,
    extract_path_hint,
    parse_env_reply,
    parse_requested_action,
    resolve_project_path,
)
from .config import get_config
from .environments import (
    ENVIRONMENT_CHOICES,
    InvalidTargetError,
    validate_environments,
    validate_provider,
)
from .models import EnvironmentConfig
from .observability import log_event, span

ACTIONS = {"/init", "/plan", "/deploy", "/destroy"}
_CANCEL_WORDS = {"cancel", "cancelar", "cancela", "/cancel"}


@dataclass
class Request:
    """What a person asked for, completed question by question."""

    action: str
    instruction: str
    environments: list[str] = field(default_factory=list)
    project: str | None = None
    provider: str | None = None
    dry_run: bool | None = None


@dataclass
class Destroy:
    """Environments waiting for their name to be typed."""

    project: str
    environments: list[str]
    confirmations: dict[str, str] = field(default_factory=dict)

    @property
    def pending(self) -> str:
        return next(env for env in self.environments if env not in self.confirmations)


async def run_conversation(lines: Iterable[str], write: Callable[[str], None], log_file: str | None = None) -> None:
    def emit(event: dict) -> None:
        write(json.dumps(event, default=str))

    config = get_config()
    emit({"type": "ready", "log_file": log_file, "llm_provider": config.llm_backend, "llm_model": config.llm_model})
    conversation = Conversation(emit)
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        try:
            command = json.loads(line)
        except json.JSONDecodeError:
            log_event("cli.stream.invalid_json", level="WARNING", raw=line)
            emit({"type": "error", "message": f"Invalid JSON command: {line!r}", "recoverable": True})
            continue
        log_event("cli.stream.command", command=command)
        if command["type"] == "cancel":
            break
        await conversation.handle(command)
    emit({"type": "done"})


class Conversation:
    def __init__(self, emit: Callable[[dict], None]) -> None:
        self.emit = emit
        self.graph = build_graph()
        self.config = {"configurable": {"thread_id": str(uuid4())}}
        self.request: Request | None = None       # waiting for a project or an environment
        self.destroying: Destroy | None = None    # waiting for the name of an environment
        self.approved: list[str] = []             # environments the current proposal was approved for
        self.after_credentials: str | None = None  # "approved" | "promote"
        self.proposal_shown = False
        self.instruction = ""

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @property
    def state(self) -> dict:
        return dict(self.graph.get_state(self.config).values)

    @property
    def waiting_for(self) -> tuple[str, ...]:
        return tuple(self.graph.get_state(self.config).next)

    def say(self, text: str) -> None:
        self.emit({"type": "message", "role": "assistant", "content": text})

    def idle(self, step: str) -> None:
        self.emit({"type": "state_change", "state": "idle", "step": step})

    async def handle(self, command: dict) -> None:
        kind = command["type"]
        if kind == "message":
            await self.on_message(command)
        elif kind == "confirm":
            await self.on_confirm(bool(command.get("value", False)))
        elif kind == "promote":
            await self.on_promote(bool(command.get("value", False)))
        elif kind == "credentials":
            await self.on_credentials(command.get("values") or {})

    # ------------------------------------------------------------------
    # Messages
    # ------------------------------------------------------------------

    async def on_message(self, command: dict) -> None:
        content = command.get("content", "").strip()
        if self.destroying:
            await self.on_destroy_answer(self.destroying, content)
            return
        if self.request:
            await self.on_request_answer(self.request, content)
            return

        slash = content.split()[0].lower() if content.startswith("/") else ""
        if slash and slash not in ACTIONS:
            _handle_slash_command(content, self.graph, self.config, self.emit)
            return
        if not slash and self.state.get("current_step") == "discovery_needs_github":
            await self.on_github_url(content)
            return

        action, instruction = parse_requested_action(content)
        if action is None:
            self.say(
                "I did nothing: the message does not clearly ask for an action. "
                f"Say what to do and where, for example: deploy to hotfix. Environments: {ENVIRONMENT_CHOICES}."
            )
            return

        named = detect_environments(content)
        unknown = detect_unknown_environment(content)
        argument = content.split()[1:] if slash else []
        if not named and not unknown and len(argument) == 1:
            unknown = argument[0]
        if unknown:
            self.say(f"'{unknown}' is not a valid environment. Valid environments: {ENVIRONMENT_CHOICES}.")
            return

        environments = named or list(command.get("environments") or [])
        if not environments and action in ("plan", "deploy"):
            environments = list(self.approved)
        if len(named) > 1:
            environments = []  # "deploy the feature to prod" names two: ask which one

        await self.advance(Request(
            action=action,
            instruction=instruction,
            environments=environments,
            project=self.state.get("project_path") or command.get("project_path") or extract_path_hint(content),
            provider=command.get("provider") or detect_provider(content),
            dry_run=command.get("dry_run"),
        ))

    async def advance(self, request: Request) -> None:
        """Asks for what is missing, then runs the request."""
        self.request = None
        try:
            validate_provider(request.provider)
            if request.environments:
                validate_environments(request.environments)
        except InvalidTargetError as exc:
            self.say(str(exc))
            return

        if request.project is None:
            self.request = request
            self.say("Where is your project? Enter the path to the directory, or `.` for the current directory.")
            return
        if not request.environments and request.action != "init":
            self.request = request
            self.say(
                "Which environment?\n"
                "  **local** — Docker and AWS Emulator on this machine\n"
                "  **feature** — AWS, one for each branch feature/xxx or bugfix/xxx\n"
                "  **integration** — AWS, what a branch release/X.Y.Z has gathered\n"
                "  **release** — AWS, a mirror of prod to validate release/X.Y.Z\n"
                "  **hotfix** — AWS, a mirror of prod to validate hotfix/X.Y.Z\n"
                "  **prod** — AWS, a tag vX.Y.Z of main\n"
                "Type cancel to stop."
            )
            return

        if request.action == "destroy":
            self.destroying = Destroy(request.project, request.environments)
            self.ask_destroy(self.destroying)
        elif self.state.get("architecture_proposal"):
            await self.continue_from_proposal(request)
        else:
            await self.start(request)

    async def on_request_answer(self, request: Request, content: str) -> None:
        self.request = None
        if content.lower() in _CANCEL_WORDS:
            self.say("Cancelled. Nothing was changed.")
            return
        if request.project is None:
            project = resolve_project_path(content)
            if project is None:
                self.request = request
                self.say(f"I couldn't find a directory at `{content}`. Check the path, or type cancel.")
                return
            await self.advance(replace(request, project=project))
            return
        environment = parse_env_reply(content)
        if environment is None:
            self.request = request
            self.say(f"Choose one: {ENVIRONMENT_CHOICES}. Type cancel to stop.")
            return
        await self.advance(replace(request, environments=[environment]))

    async def on_github_url(self, content: str) -> None:
        if not await _handle_followup_message(content, self.graph, self.config, self.emit):
            return
        state = self.state
        if state.get("current_step") == "github_cloned":
            await self.run({
                **state,
                "user_message": self.instruction or content,
                "messages": [*state.get("messages", []), {"role": "user", "content": content}],
            })

    # ------------------------------------------------------------------
    # Analyse, plan and deploy
    # ------------------------------------------------------------------

    async def start(self, request: Request) -> None:
        """Analyses the project and prepares its first proposal."""
        self.approved = []
        self.proposal_shown = False
        self.instruction = request.instruction
        initial: AetherState = {
            "user_message": request.instruction,
            "project_path": request.project,
            "github_url": None,
            "target_environments": request.environments,
            "preferred_provider": request.provider,
            "dry_run": bool(request.dry_run),
            "requested_action": request.action,
            "messages": [{"role": "user", "content": request.instruction}],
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
        self.emit({"type": "state_change", "state": "analyzing", "step": "start"})
        await self.run(initial)

    async def continue_from_proposal(self, request: Request) -> None:
        """Plans or deploys the proposal that already exists, from its approval."""
        state = self.state
        if request.action == "init":
            _emit_proposal(self.emit, state["architecture_proposal"])
            self.say("Initial context ready. Use /plan to preview Terraform or /deploy to apply.")
            self.emit({"type": "done"})
            return

        already_approved = request.action == "deploy" and request.environments == self.approved
        proposal = replace(state["architecture_proposal"], environments={
            env: EnvironmentConfig(
                name=env,
                strategy="docker" if env == "local" else "ephemeral" if env == "feature" else "terraform",
            )
            for env in request.environments
        })
        # As if the proposal had just been made: what follows is its approval,
        # and then the same controls as any other deployment.
        self.graph.update_state(self.config, {
            "requested_action": request.action,
            "target_environments": request.environments,
            "preferred_provider": request.provider or state.get("preferred_provider"),
            "dry_run": bool(state.get("dry_run") if request.dry_run is None else request.dry_run),
            "architecture_proposal": proposal,
            "deployment_result": None,
            "plans": {},
            "plan_approved": None,
            "approved_plans": {},
            "promoted_to_prod": None,
            "errors": [],
            "user_approved": request.action == "plan" or already_approved,
            "user_modifications": None,
            "current_step": "proposal_ready",
        }, as_node="proposal")

        if request.action == "plan":
            self.say("Continuing from the current proposal: generating Terraform and calculating the plan.")
            await self.run(None)
        elif already_approved:
            await self.run_approved()
        else:
            _emit_proposal(self.emit, proposal)
            self.ask_approval()

    def ask_approval(self) -> None:
        target = ", ".join(self.state.get("target_environments") or [])
        self.emit({
            "type": "waiting_confirmation",
            "message": f"Do you want to proceed with this proposal in {target}?",
        })

    async def on_confirm(self, approved: bool) -> None:
        if "plan_approval" in self.waiting_for:
            self.graph.update_state(self.config, {"plan_approved": approved})
            await self.run(None)
            return
        if "confirmation" not in self.waiting_for:
            self.say("There is no proposal waiting for approval.")
            return
        self.graph.update_state(
            self.config, {"user_approved": approved, "user_modifications": None}, as_node="proposal")
        state = self.state
        deploys = state.get("requested_action") != "plan"
        self.approved = list(state.get("target_environments") or []) if approved and deploys else []
        if not approved:
            self.idle("rejected")
            return
        await self.run_approved()

    async def run_approved(self) -> None:
        state = self.state
        if state.get("requested_action") != "plan" and not state.get("dry_run"):
            envs, provider = state["target_environments"], state.get("preferred_provider") or "aws"
            if not await self.has_credentials(envs, provider, "approved"):
                return
        self.emit({"type": "state_change", "state": "planning", "step": "confirmed"})
        await self.run(None)

    async def on_promote(self, promote: bool) -> None:
        if "promotion" not in self.waiting_for:
            if {"feature", "integration"} & set(self.state.get("target_environments") or []):
                self.say("This environment cannot be promoted to prod: the version must pass through release or hotfix first.")
            else:
                self.say("There is nothing waiting to be promoted.")
            return
        self.graph.update_state(self.config, {"promoted_to_prod": promote})
        if promote:
            provider = self.state.get("preferred_provider") or "aws"
            if not await self.has_credentials(["prod"], provider, "promote"):
                return
            self.emit({"type": "state_change", "state": "deploying", "step": "promoting"})
        await self.run(None)

    # ------------------------------------------------------------------
    # Credentials
    # ------------------------------------------------------------------

    async def has_credentials(self, envs: list[str], provider: str, then: str) -> bool:
        """Asks for the credentials that are missing or not valid."""
        self.after_credentials = then
        if then == "promote":
            missing = check_prod_credentials(provider)
        else:
            missing = check_credentials_for_envs(envs, provider, "deploy")
        if missing:
            self.emit({"type": "waiting_credentials", **missing})
            return False
        if then == "promote":
            valid, detail = await validate_provider_credentials(provider)
        else:
            valid, detail = await validate_required_credentials(envs, provider, "deploy")
        if not valid:
            self.emit({"type": "error", "message": detail, "recoverable": True})
            self.emit({"type": "waiting_credentials", "message": detail, **credential_fields_for(envs, provider)})
            return False
        self.after_credentials = None
        self.say(f"✓ {detail}")
        return True

    async def on_credentials(self, values: dict) -> None:
        for key, value in values.items():
            if key in ALLOWED_CREDENTIAL_KEYS and value:
                os.environ[key] = value
        if self.after_credentials == "approved":
            self.say("Verifying credentials...")
            await self.run_approved()
        elif self.after_credentials == "promote":
            self.say("Verifying credentials...")
            await self.on_promote(True)

    # ------------------------------------------------------------------
    # Destroy
    # ------------------------------------------------------------------

    def ask_destroy(self, request: Destroy) -> None:
        env = request.pending
        self.idle("waiting_destroy")
        self.emit({
            "type": "waiting_destroy",
            "environment": env,
            "message": f"This permanently destroys the {env} environment. Type {env} to confirm; anything else cancels.",
        })

    async def on_destroy_answer(self, request: Destroy, content: str) -> None:
        if content != request.pending:
            self.destroying = None
            self.say("Cancelled. Nothing was destroyed.")
            return
        request.confirmations[request.pending] = content
        if len(request.confirmations) < len(request.environments):
            self.ask_destroy(request)
            return

        self.destroying = None
        self.emit({"type": "state_change", "state": "deploying", "step": "destroying"})
        token = _emitter_var.set(self.emit)
        try:
            outcome = await _destroy_environments(
                Path(request.project),
                request.environments,
                {**self.state, "errors": [], "destroy_confirmations": request.confirmations},
            )
        except Exception as exc:  # noqa: BLE001
            self.fail(f"Error destroying: {exc}", "deploy_error")
            return
        finally:
            _emitter_var.reset(token)
        self.show(outcome)
        if outcome["deployment_result"].success:
            self.emit({"type": "done"})
        else:
            self.fail("\n".join(outcome["errors"]), "deploy_error")

    # ------------------------------------------------------------------
    # Graph
    # ------------------------------------------------------------------

    def fail(self, message: str, step: str) -> None:
        self.emit({"type": "error", "message": message, "recoverable": True})
        self.idle(step)

    def show(self, node_output: dict) -> None:
        messages = node_output.get("messages", [])
        if messages:
            self.say(messages[-1].get("content", ""))
        step = node_output.get("current_step", "")
        if step:
            self.emit({"type": "state_change", "state": _step_to_agent_state(step), "step": step})
        proposal = node_output.get("architecture_proposal")
        if proposal and not self.proposal_shown:
            self.proposal_shown = True
            _emit_proposal(self.emit, proposal)

    async def run(self, state_or_none: AetherState | dict | None) -> None:
        """Runs the graph until its next question or its end."""
        token = _emitter_var.set(self.emit)
        try:
            with span("deployment"):
                async for event in self.graph.astream(state_or_none, self.config):
                    log_event("agent.graph.event", graph_event=event)
                    for name, output in event.items():
                        if not name.startswith("__") and isinstance(output, dict):
                            self.show(output)
        except Exception as exc:  # noqa: BLE001
            log_event("agent.graph.run.error", level="ERROR", error_type=type(exc).__name__, error=str(exc))
            self.fail(f"Internal agent error: {exc}", "internal_error")
            return
        finally:
            _emitter_var.reset(token)

        state, waiting = self.state, self.waiting_for
        result = state.get("deployment_result")
        if "promotion" in waiting:
            self.emit({
                "type": "waiting_promotion",
                "message": "The version is validated. To publish it in prod, first merge it into main and create its tag vX.Y.Z there. Publish it now?",
                "endpoints": result.endpoints if result else [],
            })
            return
        if "plan_approval" in waiting:
            self.emit({"type": "waiting_confirmation",
                       "message": f"Do you want to apply exactly this plan in {', '.join(state['plans'])}?"})
            return
        if waiting:
            self.ask_approval()
            return

        step = state.get("current_step", "")
        if step in ("discovery_needs_github", "request_rejected"):
            return
        if step.endswith("_error"):
            self.fail("\n".join(state.get("errors") or [step]), step)
            return
        if result and result.success:
            self.emit({
                "type": "deployment_complete",
                "action": state.get("requested_action") or "deploy",
                "endpoints": result.endpoints or [],
                "emulated": [r for env in (result.environments or {}).values() for r in env.get("emulated", [])],
                "environments": list((result.environments or {}).keys()),
                "provider": state.get("preferred_provider") or "aws",
            })
        self.emit({"type": "done"})


# ---------------------------------------------------------------------------
# GitHub projects, slash commands and events
# ---------------------------------------------------------------------------

async def _handle_followup_message(content: str, graph, config: dict, emit) -> bool:
    if not content:
        return False

    if content.startswith("/"):
        _handle_slash_command(content, graph, config, emit)
        return True

    state = graph.get_state(config).values
    if state.get("current_step") != "discovery_needs_github":
        return False

    if not _looks_like_github_url(content):
        emit({
            "type": "message",
            "role": "assistant",
            "content": "I need a valid GitHub URL, e.g. https://github.com/org/repo.",
        })
        return True

    emit({"type": "state_change", "state": "analyzing", "step": "github_clone"})
    emit({"type": "message", "role": "assistant", "content": "Cloning GitHub repository..."})
    try:
        target = await _clone_github_repo(content)
    except Exception as exc:  # noqa: BLE001
        emit({"type": "error", "message": f"Could not clone repository: {exc}", "recoverable": True})
        return True

    graph.update_state(config, {
        "github_url": content,
        "project_path": str(target),
        "current_step": "github_cloned",
        "messages": [
            *state.get("messages", []),
            {"role": "assistant", "content": f"Repository cloned to `{target}`. Continuing analysis..."},
        ],
    })
    return True


async def _clone_github_repo(url: str) -> Path:
    dest = Path(tempfile.mkdtemp(prefix="aetherdeploy-"))
    loop = asyncio.get_event_loop()
    cloned = await loop.run_in_executor(None, GitHubTool().clone_repo, url, dest)
    _register_temp_dir(dest)
    return cloned


# Tracks temporary directories created during this session so they can be
# cleaned up on process exit.
_temp_dirs: list[Path] = []


def _register_temp_dir(path: Path) -> None:
    import atexit
    import shutil

    _temp_dirs.append(path)
    if len(_temp_dirs) == 1:
        def _cleanup() -> None:
            for d in _temp_dirs:
                try:
                    shutil.rmtree(d, ignore_errors=True)
                except Exception:
                    pass
        atexit.register(_cleanup)


def _looks_like_github_url(value: str) -> bool:
    return bool(
        value.startswith("https://github.com/")
        or value.startswith("git@github.com:")
    )


def _handle_slash_command(content: str, graph, config: dict, emit) -> None:
    command = content.split()[0].lower()
    if command == "/help":
        emit({
            "type": "message",
            "role": "assistant",
            "content": (
                "Available commands: /help, /status, /init, /plan, /deploy, /destroy.\n"
                "You can also use natural language in English or Spanish.\n"
                "Use /status to see the current step."
            ),
        })
        return
    if command == "/status":
        state = graph.get_state(config).values
        emit({
            "type": "message",
            "role": "assistant",
            "content": f"Current status: {state.get('current_step', 'not started')}",
        })
        return
    emit({
        "type": "error",
        "message": f"Unknown command: {command}. Try /help.",
        "recoverable": True,
    })




def _step_to_agent_state(step: str) -> str:
    mapping = {
        "start": "analyzing",
        "discovery_done": "analyzing",
        "discovery_needs_github": "idle",
        "analysis_done": "planning",
        "proposal_ready": "idle",
        "confirmed": "planning",
        "needs_revision": "planning",
        "rejected": "idle",
        "generation_done": "deploying",
        "plan_ready": "success",
        "deployed": "success",
        "plan_approved": "deploying",
        "destroyed": "success",
        "deploy_error": "error",
        "promote_approved": "deploying",
        "promote_rejected": "success",
        "destroying": "deploying",
    }
    return mapping.get(step, "idle")


def _emit_proposal(emit, proposal) -> None:
    emit({
        "type": "proposal",
        "data": {
            "provider": proposal.provider,
            "region": proposal.region,
            "services": [
                {
                    "service": s.service_name,
                    "purpose": s.purpose,
                    "justification": s.justification,
                    "cost": s.estimated_monthly_cost,
                }
                for s in proposal.services
            ],
            "totalCost": proposal.total_estimated_cost,
            "securityNotes": proposal.security_notes,
            "scalabilityNotes": proposal.scalability_notes,
            "environments": [
                {
                    "name": name,
                    "strategy": env.strategy,
                }
                for name, env in proposal.environments.items()
            ],
        },
    })
