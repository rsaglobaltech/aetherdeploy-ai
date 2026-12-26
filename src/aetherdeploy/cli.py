from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Optional
from uuid import uuid4  

import typer
from rich.console import Console

from .agent.graph import build_graph
from .agent.state import AetherState
from .config import get_config
from .credentials import (
    delete_credential as _delete_credential,
    hydrate_environment as _hydrate_environment,
    is_keyring_available as _is_keyring_available,
    list_credentials as _list_credentials,
    save_credential as _save_credential,
)
from .environments import ENVIRONMENT_CHOICES, InvalidTargetError, validate_environments, validate_provider
from .machine import refused, result_of, write as write_result
from .versions import why_not_merge
from .observability import log_event, setup_logging, span, start_tracing
from .output.renderer import Renderer

app = typer.Typer(
    name="aetherdeploy",
    help="AI-powered multicloud deployment agent",
    no_args_is_help=False,
)


@app.callback()
def _root_callback() -> None:
    """Runs before every command.

    Pulls allow-listed credentials from the OS keychain into ``os.environ`` so
    the agent picks them up without exposing values on the command line or
    persisting to ``.env``. See MEJORAS.md §7.1.
    """
    try:
        _hydrate_environment()
    except Exception:  # noqa: BLE001 — hydration is best-effort; never block the CLI
        pass
    if missing := start_tracing():
        typer.echo(missing, err=True)  # the output may be JSON for a machine


console = Console()
renderer = Renderer()


# ---------------------------------------------------------------------------
# Credentials sub-app (MEJORAS.md §7.1) — manages keyring-backed secrets
# ---------------------------------------------------------------------------

creds_app = typer.Typer(help="Manage cloud credentials stored in the OS keychain.")
app.add_typer(creds_app, name="creds")


@creds_app.command("set")
def creds_set(
    key: str = typer.Argument(..., help="Credential key, e.g. AWS_ACCESS_KEY_ID"),
    value: str = typer.Option(..., "--value", "-v", help="Credential value (use stdin or interactive prompt instead for secrets)", prompt=True, hide_input=True),
    provider: Optional[str] = typer.Option(None, "--provider", "-p", help="Optional provider scope (aws/gcp/azure)"),
):
    """Store a credential in the OS keychain (Keychain / Secret Service / Credential Manager)."""
    if not _is_keyring_available():
        console.print("[red]No usable keyring backend on this system.[/red]")
        raise typer.Exit(code=2)
    try:
        _save_credential(key, value, provider=provider)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Failed to store credential: {exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Stored {key}{(' (' + provider + ')') if provider else ''} in OS keychain.[/green]")


@creds_app.command("list")
def creds_list(
    provider: Optional[str] = typer.Option(None, "--provider", "-p", help="Optional provider scope"),
):
    """Show which credentials are present (values are never displayed)."""
    if not _is_keyring_available():
        console.print("[yellow]No usable keyring backend — nothing to list.[/yellow]")
        raise typer.Exit(code=0)
    presence = _list_credentials(provider=provider)
    for key, stored in sorted(presence.items()):
        mark = "✓" if stored else "—"
        console.print(f"  {mark} {key}")


@creds_app.command("delete")
def creds_delete(
    key: str = typer.Argument(...),
    provider: Optional[str] = typer.Option(None, "--provider", "-p"),
):
    """Remove a credential from the OS keychain."""
    if _delete_credential(key, provider=provider):
        console.print(f"[green]Removed {key} from keychain.[/green]")
    else:
        console.print(f"[yellow]No stored value for {key}.[/yellow]")


# ---------------------------------------------------------------------------
# GitHub sub-app
# ---------------------------------------------------------------------------

github_app = typer.Typer(help="Prepare a project so that GitHub deploys it without stored keys.")
app.add_typer(github_app, name="github")


@github_app.callback()
def _github_callback() -> None:
    """Keeps `init` as a subcommand although it is the only one."""


@github_app.command("init")
def github_init(
    test_account: str = typer.Option(..., "--test-account", help="AWS account of feature and integration (12 digits)"),
    prod_account: str = typer.Option(..., "--prod-account", help="AWS account of release, hotfix and prod (12 digits)"),
    project: str = typer.Option(".", "--project", "-p", help="Path to the repository"),
    repo: Optional[str] = typer.Option(None, "--repo", help="owner/name in GitHub; by default, the remote 'origin'"),
    aetherdeploy_commit: Optional[str] = typer.Option(
        None, "--aetherdeploy-commit", help="Commit of AetherDeploy the workflows install; by default, the one running"),
    overwrite: bool = typer.Option(False, "--overwrite", help="Replace also the files somebody changed, losing those changes"),
):
    """Write the workflows and the AWS permissions of a repository. Changes nothing in AWS nor in GitHub."""
    from .github import setup

    try:
        written = setup.init(Path(project).resolve(), {"test": test_account, "prod": prod_account},
                             repo, aetherdeploy_commit, overwrite)
    except setup.SetupError as exc:
        console.print(str(exc), style="red", markup=False)
        raise typer.Exit(1) from exc
    for name in written:
        console.print(f"  {name}", markup=False)
    console.print("\nNothing changed in AWS nor in GitHub. The next steps are in .github/aetherdeploy/README.md.", markup=False)


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------

# Real environments that a machine deploys without a person approving the proposal.
_WITHOUT_APPROVAL = ("local", "feature", "integration")


def _refuse(message: str, machine: bool, result_file: Path | None = None) -> typer.Exit:
    """Ends a run that did nothing, saying why."""
    console.print(message, style="red", markup=False)
    if machine:
        write_result(refused(message), result_file)
    return typer.Exit(2)


def _require_target(envs: list[str] | None, provider: str | None, machine: bool = False,
                    result_file: Path | None = None) -> list[str]:
    """Asks for the environment when it is missing and refuses an unknown target."""
    if machine and not envs:
        raise _refuse(f"Missing --env. Environments: {ENVIRONMENT_CHOICES}.", machine, result_file)
    try:
        validate_provider(provider)
        if not envs:
            envs = [typer.prompt(f"Which environment? ({ENVIRONMENT_CHOICES})").strip()]
        return validate_environments(envs)
    except InvalidTargetError as exc:
        raise _refuse(str(exc), machine, result_file) from exc


@app.command()
def deploy(
    instruction: str = typer.Argument(..., help="Natural language instruction"),
    project: str = typer.Option(".", "--project", "-p", help="Path to the project"),
    provider: Optional[str] = typer.Option(None, "--provider", help="Cloud provider (aws/gcp/azure)"),
    env: Optional[list[str]] = typer.Option(None, "--env", "-e", help=f"Target environment: {ENVIRONMENT_CHOICES}"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Generate IaC only; do not deploy"),
    persist: bool = typer.Option(
        False, "--persist",
        help="Persist agent state to ~/.aetherdeploy/agent.sqlite so the session can be resumed.",
    ),
    plan_only: bool = typer.Option(
        False, "--plan-only", help="release, hotfix and prod: calculate and keep the plan, without applying it"),
    non_interactive: bool = typer.Option(
        False, "--non-interactive", help="Never ask: end with an error when a decision is missing, and with a JSON result"),
    result_file: Optional[Path] = typer.Option(None, "--result-file", help="With --non-interactive: also write the JSON result here"),
):
    """Deploy a project to the cloud using natural language."""
    log_path = setup_logging()
    env = _require_target(env, provider, non_interactive, result_file)
    need_plan = [name for name in env if name not in _WITHOUT_APPROVAL]
    if plan_only and len(need_plan) < len(env):
        raise _refuse("--plan-only is for release, hotfix and prod.", non_interactive, result_file)
    if non_interactive and need_plan and not plan_only and not dry_run:
        name = need_plan[0]
        raise _refuse(
            f"{name} needs a plan approved by a person, and there is none. Calculate it with --plan-only, read it, "
            f"and apply it with: aetherdeploy apply <plan> --env {name}", non_interactive, result_file)
    if persist:
        from .agent.graph import _ENV_PERSIST_PATH, default_checkpoint_path
        os.environ[_ENV_PERSIST_PATH] = str(default_checkpoint_path())
    log_event(
        "cli.deploy.start",
        instruction=instruction,
        project=project,
        provider=provider,
        environments=env,
        dry_run=dry_run,
        persist=persist,
        log_file=str(log_path),
    )
    _run(_deploy_async(instruction, project, provider, env, dry_run, persist, plan_only=plan_only,
                       machine=non_interactive, result_file=result_file), non_interactive, result_file)


def _run(deployment, machine: bool, result_file: Path | None) -> None:
    """A machine always gets a result, even when something unexpected fails."""
    try:
        with span("deployment"):  # every step hangs from it: one deployment, one trace
            asyncio.run(deployment)
    except typer.Exit:
        raise
    except Exception as exc:
        if not machine:
            raise
        log_event("cli.deploy.error", level="ERROR", error_type=type(exc).__name__, error=str(exc))
        write_result(refused(f"Unexpected error: {exc}"), result_file)
        raise typer.Exit(1) from exc


@app.command()
def apply(
    plan: str = typer.Argument(..., help="The plan you read and approve, as --plan-only named it"),
    env: str = typer.Option(..., "--env", "-e", help="Environment of the plan: release, hotfix or prod"),
    project: str = typer.Option(".", "--project", "-p", help="Path to the project"),
    provider: Optional[str] = typer.Option(None, "--provider", help="Cloud provider (aws/gcp/azure)"),
    non_interactive: bool = typer.Option(False, "--non-interactive", help="Never ask, and end with a JSON result"),
    result_file: Optional[Path] = typer.Option(None, "--result-file", help="With --non-interactive: also write the JSON result here"),
):
    """Apply exactly a plan that was calculated before. Running this approves it."""
    log_path = setup_logging()
    if env in _WITHOUT_APPROVAL:
        raise _refuse("Only release, hotfix and prod have plans to approve.", non_interactive, result_file)
    envs = _require_target([env], provider, non_interactive, result_file)
    log_event("cli.apply.start", plan=plan, project=project, environments=envs, log_file=str(log_path))
    _run(_deploy_async("apply an approved plan", project, provider, envs, False, approved_plans={env: plan},
                       machine=non_interactive, result_file=result_file), non_interactive, result_file)


@app.command("check-pr")
def check_pr(
    head: str = typer.Option(..., "--head", help="Branch of the pull request"),
    base: str = typer.Option(..., "--base", help="Branch it goes to"),
):
    """Check that a pull request goes where its branch belongs."""
    problem = why_not_merge(head, base)
    if problem:
        console.print(problem, style="red", markup=False)
        raise typer.Exit(1)
    console.print(f"{head} can go to {base}.", markup=False)


@app.command()
def destroy(
    project: str = typer.Option(".", "--project", "-p", help="Path to the project"),
    provider: Optional[str] = typer.Option(None, "--provider", help="Cloud provider (aws/gcp/azure)"),
    env: Optional[list[str]] = typer.Option(None, "--env", "-e", help=f"Environment to destroy: {ENVIRONMENT_CHOICES}"),
    closed_branch: Optional[str] = typer.Option(
        None, "--closed-branch",
        help="Branch of a closed pull request: destroys its feature environment without asking",
    ),
    confirm: Optional[str] = typer.Option(None, "--confirm", help="The name of the environment, typed by the person who confirms it"),
    branch: Optional[str] = typer.Option(None, "--branch", help="With --env integration: the branch release/X.Y.Z it belongs to"),
):
    """Destroy all resources and applications created by AetherDeploy."""
    log_path = setup_logging()
    env = _require_target(env, provider)
    log_event(
        "cli.destroy.start",
        project=project,
        provider=provider,
        environments=env,
        log_file=str(log_path),
    )

    confirmations: dict[str, str] = {}
    for name in env if closed_branch is None else []:
        console.print(
            f"\n[bold red]WARNING:[/bold red] this permanently destroys the [yellow]{name}[/yellow] environment."
        )
        typed = confirm if confirm is not None else typer.prompt(
            f"Type {name} to confirm", default="", show_default=False).strip()
        if typed != name:
            console.print("[dim]Destroy cancelled. Nothing was destroyed.[/dim]")
            raise typer.Exit(0 if confirm is None else 1)
        confirmations[name] = typed

    asyncio.run(_destroy_async(project, provider, env, confirmations, closed_branch, branch))


@app.command(name="stream", hidden=True)
def stream_mode():
    """JSON-lines stream mode for the Ink frontend. Internal use."""
    log_path = setup_logging()
    log_event("cli.stream.start", log_file=str(log_path))
    asyncio.run(_stream_mode(str(log_path)))


@app.command()
def analyze(
    project: str = typer.Option(".", "--project", "-p", help="Path to the project"),
    output: str = typer.Option("text", "--output", "-o", help="Output format: text | json"),
    llm: bool = typer.Option(False, "--llm", help="Force LLM enrichment pass (requires LLM backend)"),
):
    """Analyse a project and show what AetherDeploy understands. No deployment, no credentials."""
    asyncio.run(_analyze_async(project, output, llm))


@app.command()
def doctor(
    output: str = typer.Option("text", "--output", "-o", help="Output format: text | json"),
):
    """Pre-flight check: Terraform, Docker, LLM backend, cloud credentials."""
    from .cli_doctor import run_checks
    from dataclasses import asdict

    report = run_checks()
    if output == "json":
        import json as _json
        payload = {
            "checks": [asdict(c) for c in report.checks],
            "exit_code": report.exit_code,
        }
        console.print_json(_json.dumps(payload))
        raise typer.Exit(report.exit_code)

    symbol = {"ok": "[green]✓[/green]", "warn": "[yellow]![/yellow]",
              "fail": "[red]✗[/red]", "skip": "[dim]-[/dim]"}
    for c in report.checks:
        line = f"  {symbol[c.status]}  [bold]{c.name}[/bold]"
        if c.detail:
            line += f" — {c.detail}"
        console.print(line)
        if c.status in ("warn", "fail") and c.hint:
            console.print(f"       [dim]hint:[/dim] {c.hint}")

    console.print()
    if report.exit_code:
        console.print("[red bold]Some checks failed.[/red bold] Fix the issues above before running `deploy`.")
    elif report.has_warnings:
        console.print("[yellow]All required checks passed (with warnings).[/yellow]")
    else:
        console.print("[green bold]All checks passed.[/green bold]")
    raise typer.Exit(report.exit_code)


@app.command()
def solve(
    project: str = typer.Option(".", "--project", "-p", help="Path to the project"),
    provider: str = typer.Option("aws", "--provider", help="Cloud provider (aws only for now)"),
    region: str = typer.Option("us-east-1", "--region", help="Deployment region"),
    budget: Optional[int] = typer.Option(None, "--budget", help="Monthly USD budget cap"),
    p99: Optional[int] = typer.Option(None, "--p99", help="SLO p99 latency in milliseconds"),
    output: str = typer.Option("text", "--output", "-o", help="Output format: text | markdown | json"),
):
    """Run the CP-SAT solver and emit up to 3 Pareto-optimal proposals (MEJORAS.md §13)."""
    from .analyzers.detector import ProjectDetector
    from .explain import render_markdown, render_text
    from .solver_adapter import solve_to_proposals
    from .workload import SLO, WorkloadFingerprint

    topology = ProjectDetector().detect_topology(Path(project).resolve())
    fingerprint = WorkloadFingerprint.from_topology(topology)
    if budget:
        fingerprint.budget_usd_month = budget
    if p99:
        fingerprint.slo = SLO(p99_latency_ms=p99)

    proposals = solve_to_proposals(fingerprint, provider=provider, region=region)
    if not proposals:
        console.print(
            "[red]Solver returned no feasible proposals.[/red] "
            "Try relaxing --budget or check that hints have valid alternatives."
        )
        raise typer.Exit(1)

    if output == "json":
        import json as _json
        from dataclasses import asdict
        console.print_json(_json.dumps([asdict(p) for p in proposals]))
        raise typer.Exit(0)

    for p in proposals:
        if output == "markdown":
            console.print(render_markdown(p))
        else:
            console.print(render_text(p))
        console.print("─" * 60)


@app.command()
def explain(
    thread_id: Optional[str] = typer.Argument(None, help="Thread ID from a persisted run; omit to read the most recent."),
    output: str = typer.Option("markdown", "--output", "-o", help="Output format: markdown | text"),
    save: Optional[Path] = typer.Option(None, "--save", help="Write the ADR markdown to this path."),
):
    """Render the decision graph (ADR) for a persisted proposal."""
    from .cli_history import list_threads
    from .agent.graph import _ENV_PERSIST_PATH, build_graph, default_checkpoint_path
    from .explain import render_markdown, render_text

    db = default_checkpoint_path()
    if not db.exists():
        console.print(
            "[yellow]No persisted threads found. Run `aetherdeploy deploy --persist ...` first.[/yellow]"
        )
        raise typer.Exit(1)
    os.environ[_ENV_PERSIST_PATH] = str(db)

    if thread_id is None:
        records = list_threads(limit=1)
        if not records:
            console.print("[yellow]Checkpoint DB is empty.[/yellow]")
            raise typer.Exit(1)
        thread_id = records[0].thread_id

    graph = build_graph()
    snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
    proposal = snapshot.values.get("architecture_proposal") if snapshot else None
    if proposal is None:
        console.print(f"[red]No proposal stored for thread '{thread_id}'.[/red]")
        raise typer.Exit(1)

    rendered = render_markdown(proposal) if output == "markdown" else render_text(proposal)
    if save:
        save.write_text(rendered, encoding="utf-8")
        console.print(f"[green]Wrote {save}[/green]")
    else:
        console.print(rendered)


@app.command()
def history(
    output: str = typer.Option("text", "--output", "-o", help="Output format: text | json"),
    limit: int = typer.Option(50, "--limit", help="Max entries to show"),
):
    """List persisted agent threads from the checkpoint database."""
    from .cli_history import list_threads
    try:
        records = list_threads(limit=limit)
    except FileNotFoundError as exc:
        console.print(f"[yellow]{exc}[/yellow]")
        raise typer.Exit(0)

    if not records:
        console.print("[dim]No threads recorded yet. Run `aetherdeploy deploy --persist ...` first.[/dim]")
        raise typer.Exit(0)

    if output == "json":
        import json as _json
        from dataclasses import asdict
        console.print_json(_json.dumps([asdict(r) for r in records]))
        raise typer.Exit(0)

    from rich.table import Table
    table = Table(title="Persisted agent threads")
    table.add_column("thread_id", style="cyan", no_wrap=True)
    table.add_column("last step")
    table.add_column("action")
    table.add_column("project")
    table.add_column("timestamp", style="dim")
    for r in records:
        table.add_row(
            r.thread_id,
            r.last_step or "—",
            r.requested_action or "—",
            r.project_path or "—",
            r.last_checkpoint_ts or "—",
        )
    console.print(table)


@app.command()
def resume(
    thread_id: str = typer.Argument(..., help="Thread ID from `aetherdeploy history`"),
    approve: Optional[bool] = typer.Option(
        None, "--approve/--reject",
        help="Answer the pending question without asking. Omit it to see the proposal and decide.",
    ),
):
    """Resume a persisted agent thread that was interrupted at a HIL checkpoint."""
    from .agent.graph import _ENV_PERSIST_PATH, build_graph, default_checkpoint_path
    db_path = default_checkpoint_path()
    if not db_path.exists():
        console.print(f"[red]No checkpoint database at {db_path}.[/red]")
        raise typer.Exit(1)
    os.environ[_ENV_PERSIST_PATH] = str(db_path)
    graph = build_graph()
    config = {"configurable": {"thread_id": thread_id}}

    snapshot = graph.get_state(config)
    if snapshot is None or not snapshot.values:
        console.print(f"[red]Thread '{thread_id}' not found.[/red]")
        raise typer.Exit(1)
    if not snapshot.next:
        console.print(f"[green]Thread '{thread_id}' is already complete. Nothing to do.[/green]")
        raise typer.Exit(0)

    console.print(f"Resuming thread [cyan]{thread_id}[/cyan] at node {snapshot.next}…")

    asyncio.run(_finish(graph, config, approve))


# ---------------------------------------------------------------------------
# Async implementations
# ---------------------------------------------------------------------------

async def _analyze_async(project: str, output: str, use_llm: bool) -> None:
    """Pure analysis — no graph, no credentials, no Terraform."""
    import json as _json
    from .analyzers.detector import ProjectDetector
    from .analyzers.llm_enricher import LLMAnalysisEnricher
    from .agent.nodes.analysis import _rebuild_topology_with_hints

    path = Path(project).resolve()
    topology = ProjectDetector().detect_topology(path)

    enricher = LLMAnalysisEnricher()
    if use_llm or enricher._should_enrich(topology.all_hints, topology.service_count, path):
        enrichment = await enricher.enrich(
            static_hints=topology.all_hints,
            service_count=topology.service_count,
            project_path=path,
        )
        if enrichment.llm_used:
            topology = _rebuild_topology_with_hints(topology, enrichment.hints)
            import dataclasses as _dc
            topology = _dc.replace(topology, llm_reasoning=enrichment.reasoning or None)

    if output == "json":
        data = {
            "project_name": topology.project_name,
            "profile": topology.profile,
            "service_count": topology.service_count,
            "services": [
                {
                    "name": s.name,
                    "language": s.language,
                    "framework": s.framework,
                    "hints": s.hints,
                    "ports": s.ports,
                }
                for s in topology.services
            ],
            "all_hints": topology.all_hints,
            "has_compose": topology.has_compose,
        }
        console.print(_json.dumps(data, indent=2))
        return

    # Text output
    console.print(f"\n[bold]Project Analysis — {topology.project_name}[/bold]")
    console.rule()
    console.print(f"Profile      [cyan]{topology.profile.upper()}[/cyan]")
    console.print(f"Services     {topology.service_count}")
    for svc in topology.services:
        lang = f"{svc.language}" + (f" ({svc.framework})" if svc.framework else "")
        ports_str = ", ".join(str(p) for p in svc.ports) if svc.ports else "—"
        console.print(f"  ├─ {svc.name:<40} {lang:<30} ports: {ports_str}")

    notable = [h for h in topology.all_hints if h != "api-only"]
    if notable:
        console.print(f"Signals      {', '.join(notable)}")

    reasoning = topology.llm_reasoning
    if reasoning:
        console.print(f"LLM note     [dim]{reasoning}[/dim]")

    console.print()
    console.print(
        "Run [bold]aetherdeploy deploy[/bold] to propose infrastructure, "
        "or [bold]aetherdeploy deploy --dry-run[/bold] to preview Terraform."
    )


async def _deploy_async(
    instruction: str,
    project: str,
    provider: str | None,
    envs: list[str],
    dry_run: bool,
    persist: bool = False,
    plan_only: bool = False,
    approved_plans: dict[str, str] | None = None,
    machine: bool = False,
    result_file: Path | None = None,
) -> None:
    graph = build_graph()
    thread_id = str(uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    initial_state: AetherState = {
        "user_message": instruction,
        "project_path": project,
        "github_url": None,
        "target_environments": envs,
        "preferred_provider": provider,
        "dry_run": dry_run,
        "plan_only": plan_only,
        "approved_plans": approved_plans or {},
        "requested_action": "deploy",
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

    if persist:
        console.print(f"Session: {thread_id}")

    async for event in graph.astream(initial_state, config):
        _handle_event(event)
    # A plan-only run changes nothing, and an approved plan was already decided.
    await _finish(graph, config, True if machine or plan_only or approved_plans else None, machine=machine, result_file=result_file)


def _said_yes(answer: str) -> bool:
    return answer.strip().lower() in ("y", "yes", "s", "si", "sí")


async def _finish(graph, config: dict, first_answer: bool | None = None, machine: bool = False,
                  result_file: Path | None = None) -> None:
    """Answers the pending approvals of a session and runs it to its end.

    ``first_answer`` replaces only the first question; later ones are asked, or
    answered with no when there is only a ``machine``.
    """
    while graph.get_state(config).next:
        snapshot = graph.get_state(config)
        values = snapshot.values
        answer, first_answer = first_answer, False if machine else None

        if "promotion" in snapshot.next:
            result = values.get("deployment_result")
            endpoints = ", ".join(result.endpoints) if result else ""
            validated_in = ", ".join(values["target_environments"])
            console.print(f"\n[bold green]✓ The version is validated in {validated_in}.[/bold green]")
            console.print(f"  Endpoints: [cyan]{endpoints or '—'}[/cyan]")
            if answer is None:
                try:
                    answer = _said_yes(typer.prompt(
                        "\nPublish it in prod? Merge it into main and create its tag vX.Y.Z there before answering", default="n"))
                except typer.Abort:  # nobody to answer: what was asked for is already deployed
                    answer = False
            graph.update_state(config, {"promoted_to_prod": answer})
        elif "plan_approval" in snapshot.next:
            if answer is None:
                targets = ", ".join(values["plans"])
                answer = _said_yes(typer.prompt(f"\nDo you want to apply exactly this plan in {targets}?", default="n"))
            graph.update_state(config, {"plan_approved": answer})
        else:
            proposal = values.get("architecture_proposal")
            if proposal:
                renderer.render_proposal(proposal)
            modifications = None
            if answer is None:
                target = ", ".join(values.get("target_environments") or [])
                answer = _said_yes(typer.prompt(f"\nDo you want to proceed with this proposal in {target}?", default="n"))
                if not answer:
                    modifications = typer.prompt("What changes do you want? (enter to cancel)", default="") or None
            graph.update_state(config, {"user_approved": answer, "user_modifications": modifications})

        async for event in graph.astream(None, config):
            _handle_event(event)

    final = graph.get_state(config).values
    try:
        _report(final)
    finally:
        if machine:
            write_result(result_of(final), result_file)


def _report(final: dict) -> None:
    """Shows how the session ended; a failure leaves a non-zero exit code."""
    result = final.get("deployment_result")
    if result and not str(final.get("current_step", "")).startswith("plan_"):
        renderer.render_deployment_result(result)
    if final.get("current_step") in ("rejected", "promote_rejected", "plan_rejected"):
        return
    if final.get("current_step") == "plan_waiting" and final.get("plan_only"):
        for env, plan in final["plans"].items():
            console.print(f"To apply it: aetherdeploy apply {plan['id']} --env {env}", markup=False, soft_wrap=True)
        return
    if result is None or not result.success or final.get("errors"):
        for error in final.get("errors") or []:
            console.print(error, style="red", markup=False)
        raise typer.Exit(1)


async def _destroy_async(
    project: str,
    provider: str | None,
    envs: list[str],
    confirmations: dict[str, str],
    closed_branch: str | None = None,
    branch: str | None = None,
) -> None:
    """Destroy infrastructure by running terraform destroy for each environment."""
    project_path = Path(project)
    tf_base = project_path / ".aetherdeploy" / "terraform"

    # With the state in AWS, nothing generated here is needed to destroy.
    only_here = get_config().state_backend != "remote"
    if only_here and not tf_base.exists() and envs != ["local"] and closed_branch is None:
        console.print(
            f"[yellow]No .aetherdeploy/terraform directory found in {project}.[/yellow]\n"
            "Nothing was destroyed."
        )
        raise typer.Exit(1)

    from .agent.nodes.execution import _destroy_environments, _emitter_var

    def _emit(event: dict) -> None:
        msg_type = event.get("type", "")
        if msg_type == "message":
            renderer.render_message(event.get("role", "assistant"), event.get("content", ""))
        elif msg_type == "progress":
            renderer.render_step(event.get("step", ""))
        elif msg_type == "error":
            console.print(f"[red]Error:[/red] {event.get('message', '')}")

    state: AetherState = {
        "user_message": "destroy",
        "project_path": project,
        "github_url": None,
        "target_environments": envs,
        "preferred_provider": provider,
        "dry_run": False,
        "requested_action": "destroy",
        "destroy_confirmations": confirmations,
        "closed_branch": closed_branch,
        "destroy_branch": branch,
        "messages": [],
        "current_step": "start",
        "errors": [],
        "terraform_configs": {},
        "docker_compose": None,
        "project_analysis": None,
        "architecture_proposal": None,
        "deployment_result": None,
        "user_approved": True,
        "user_modifications": None,
    }

    token = _emitter_var.set(_emit)
    try:
        result_dict = await _destroy_environments(project_path, envs, state)
    finally:
        _emitter_var.reset(token)

    _report(result_dict)


def _handle_event(event: dict) -> None:
    for node_name, node_output in event.items():
        if node_name.startswith("__"):
            continue
        if not isinstance(node_output, dict):
            continue
        step = node_output.get("current_step", "")
        messages = node_output.get("messages", [])
        if messages:
            last = messages[-1]
            renderer.render_message(last.get("role", "assistant"), last.get("content", ""))
        if step:
            renderer.render_step(step)


async def _stream_mode(log_file: str | None = None) -> None:
    """Reads JSON commands from stdin and emits JSON events to stdout."""
    from .conversation import run_conversation

    await run_conversation(sys.stdin, lambda line: print(line, flush=True), log_file)


if __name__ == "__main__":
    app()
