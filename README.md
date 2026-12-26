<br>

```
    ___         __  __              ____             __
   /   | ___   / /_/ /_  ___  ____/ __ \___  ____  / /___  __  __
  / /| |/ _ \ / __/ __ \/ _ \/ __/ / / / _ \/ __ \/ / __ \/ / / /
 / ___ /  __// /_/ / / /  __/ / / /_/ /  __/ /_/ / / /_/ / /_/ /
/_/  |_\___/ \__/_/ /_/\___/_/  \____/\___/ .___/_/\____/\__, /
                                          /_/            /____/
```

**Deploy anything, anywhere — just describe it.**

[![Python](https://img.shields.io/badge/python-3.11+-blue?style=flat-square&logo=python)](https://python.org)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.2+-orange?style=flat-square)](https://github.com/langchain-ai/langgraph)
[![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)](LICENSE)

---

AetherDeploy is an AI agent that reads your codebase, proposes an optimal cloud architecture, and deploys it — all from a single natural-language instruction. No YAML to write, no cloud console to navigate.

```bash
aetherdeploy deploy "deploy my FastAPI app to production on AWS"
```

That's it. The agent handles the rest.

---

## How it works

AetherDeploy runs a graph of specialised nodes that take your project from source code to live infrastructure:

```
 Your instruction
       │
  ① Discovery          ── finds your project (local dir or GitHub URL)
       │
  ② Analysis           ── detects stack, frameworks, services, complexity
       │
  ③ Proposal           ── builds optimal architecture (deterministic + AI cost pass)
       │
  ④ ◉ Human review     ── you approve or tweak the plan (Human-in-the-Loop)
       │
  ⑤ Generation         ── writes Terraform + Docker Compose files
       │
  ⑥ Execution          ── runs terraform init / plan / apply (in AWS Emulator for local)
       │
  ⑦ ◉ Promote?         ── optionally promote from feature → prod
       │
  ⑧ Done               ── live endpoints returned to you
```

Two **Human-in-the-Loop** checkpoints (`◉`) ensure you always approve before infrastructure changes happen.

---

## Features

| | |
|---|---|
| **Natural language** | English or Spanish — slash commands optional |
| **Cloud** | AWS. GCP and Azure are rejected until their templates work |
| **Six environments** | `local` (Docker + AWS Emulator) · `feature`, `integration`, `release`, `hotfix` and `prod` (real cloud) |
| **AI cost optimization** | LLM replaces each service with the cheapest valid alternative from a curated catalog |
| **Stack auto-detection** | Python · Node.js · Go · Java · Dockerfile |
| **IaC generation** | Terraform templates per cloud tier (nano → enterprise) |
| **GitHub** | Workflows that deploy each branch without stored AWS keys · paste a repo URL when no local project is found |
| **Interactive TUI** | Beautiful terminal UI built with Ink |
| **Programmatic SDK** | Embed in your own tools with a clean Python API |
| **OpenTelemetry** | Full tracing support with Langfuse / OTLP backends |
| **Offline-first LLM** | Works with local Ollama models; Anthropic Claude supported |

---

## Quick start

### 1 — Install

```bash
# Core (no cloud SDKs)
pip install aetherdeploy

# With AWS support
pip install "aetherdeploy[aws]"

# With everything
pip install "aetherdeploy[all]"
```

> **Requires:** Python 3.11+, Terraform CLI, Docker

### 2 — Configure

```bash
cp .env.example .env
```

```ini
# .env

# LLM backend: "ollama" (free, local) or "anthropic" (Claude API)
AETHER_LLM_BACKEND=ollama
AETHER_LLM_MODEL=gemma3:12b

# Cloud provider defaults
AETHER_DEFAULT_PROVIDER=aws
AETHER_DEFAULT_REGION=us-east-1
```

### 3 — Deploy

```bash
# From your project directory, in a branch feature/xxx
aetherdeploy deploy "deploy this" --env feature

# Or point to a specific path / environment
aetherdeploy deploy "ship the release" --project ./my-app --env release

# Preview what would happen without applying
aetherdeploy deploy "plan prod deployment" --env prod --dry-run
```

---

## Interactive TUI

Launch the full terminal interface:

```bash
npx aetherdeploy
# or, after building the UI
node cli-ui/bin/aetherdeploy.js
```

You get a chat-like interface with live progress, proposal panels, and credential prompts — no browser needed.

```
┌─ AetherDeploy ──────────────────────────────────────────────────────────────┐
│                                                                              │
│  ✓ Stack detected: Python + FastAPI (profile: SMALL)                         │
│                                                                              │
│  ┌─ Architecture Proposal ─────────────────────────────────────────────────┐│
│  │  Provider: AWS  ·  Region: us-east-1  ·  Est. cost: ~$82-585/month      ││
│  │                                                                          ││
│  │  compute    ECS Fargate                   ~$20-120  containers           ││
│  │  networking CloudFront + ALB              ~$16-60   HTTPS address        ││
│  │  database   RDS Aurora Serverless v2      ~$45-400  PostgreSQL           ││
│  │  secrets    Secrets Manager               ~$1-5     database credentials ││
│  └──────────────────────────────────────────────────────────────────────────┘│
│                                                                              │
│  Proceed with this proposal? [Y/n]  _                                        │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Slash commands

| Command | Description |
|---------|-------------|
| `/init` | Analyse the project and generate a proposal — no deployment |
| `/plan` | Generate Terraform and run `terraform plan` without applying |
| `/deploy` | Apply the proposal to the selected environment |
| `/destroy` | Destroy one environment, after you type its name |
| `/status` | Show the current agent step |
| `/help` | List available commands |

All commands also work as natural language — the agent understands both.

---

## Environments

| Environment | What happens |
|-------------|--------------|
| `local` | App in Docker; its Terraform is applied in AWS Emulator. No AWS account, no cost |
| `feature` | One for each branch, small, with an empty database |
| `integration` | One for each release: everything it has gathered, together |
| `release` | A mirror of `prod` where a planned version is validated |
| `hotfix` | A mirror of `prod` where an urgent fix is validated |
| `prod` | The published version |

There is no default environment: AetherDeploy asks when you do not name one.

### Which branch goes where

The branch or the tag decides; any other is refused.

| Branch or tag | Comes from | Is merged into | Environment |
|---|---|---|---|
| `feature/xxx`, `bugfix/xxx` | the open release | that release | `feature` |
| `release/X.Y.Z` | `main` | `main` | `integration`, `release` |
| `hotfix/X.Y.Z` | the tag in `prod` | `main`, then the open release | `hotfix` |
| tag `vX.Y.Z` of `main` | | | `prod` |

- `main` (or `master`) is what is in `prod`. There is no `develop`.
- `prod` receives exactly the image or the files that were validated in `release` or `hotfix`: nothing is built again.
- A version that lacks a fix already published is refused, and so is a tag that moved.
- `release` and `hotfix` cost like `prod` while they exist. Their database is a **temporary copy of the one in `prod`,
  with real data**; the cache, the queues and the files are not copied. Destroy them when you finish.

### Plans

`release`, `hotfix` and `prod` are only changed by a plan that a person read. It is kept encrypted for 24 hours, and
what is applied is that plan or nothing.

```bash
aetherdeploy deploy "calculate it" --env release --plan-only   # changes nothing, and names the plan
aetherdeploy apply <plan> --env release                        # running this approves it
```

Terraform refuses the plan if its state changed in between. It does not notice changes made by hand in the console.

### Local

Needs Docker and Terraform. [AWS Emulator](https://docs.aws.amazon.com/emulator/latest/userguide/what-is-service.html)
is Amazon's local emulator; Amazon publishes no image, so the first deployment builds one with the steps of its guide.

- Nothing reaches AWS: your credentials and AWS settings are not passed to Terraform or to the app.
- Each project has its own emulator (up to 2 GiB of memory). What it holds is lost when it stops, so every deployment
  starts from an empty one.
- It does not check permissions as AWS does: a local deployment that works says nothing about security.
- Its telemetry is off. `AETHER_EMULATOR_TELEMETRY=on` turns it on.
- To update it: `docker image rm aetherdeploy-aws-emulator && docker builder prune`, then deploy again.
- A local environment started by an earlier version is not removed by `destroy`: use `docker compose -p aetherdeploy down`.

### Before a real deployment

Every real environment needs, in this order: your approval, AWS credentials, secrets, policy, cost, quotas and image checks.
[Checkov](https://www.checkov.io) must be installed (`pip install checkov`); without a scanner the deployment stops.
Rule `CKV_AWS_260` (port 80 open to the internet) always blocks; no template opens it.

[Grype](https://github.com/anchore/grype#installation) must be installed too, if the project has a server. The image is checked
before it is published, and the validated one again before it reaches prod. A critical or high vulnerability that already has a
fix stops the deployment; those without a fix are counted in the result. The first check downloads a database that takes about
4 GB of disk.

To accept a risk for a while, write it in `.github/aetherdeploy/exceptions.json`, with its reason and a date at most 30 days away:

```json
[{"rule": "CVE-2026-12345", "reason": "The fix breaks the login; update planned for sprint 12", "until": "2027-01-20"}]
```

`rule` is a vulnerability or a rule of Checkov. The plan and the result show every exception they use. There is no other way:
`AETHER_ALLOW_POLICY`, a `.checkov.yaml`, a `.grype.yaml` and skip comments have no effect in a real environment.

The project also needs:

- **One application.** A project with several (services built by Compose, or folders without a root Dockerfile) is refused.
- **A Dockerfile**, if it has a server. The application must listen on the port in `PORT`.
- **Its compiled files**, if it is a static site: run its build before deploying.
- **Git**, with the branch or the tag of the environment.
- **Its external keys**, those of its `.env.example`, such as `PAYMENTS_API_KEY`: set
  `AETHER_SECRET_VALUE_<ENVIRONMENT>_<KEY>`. `release` and `hotfix` never take the one of `prod`. Terraform writes them in
  Secrets Manager, and they are in no plan and in no state.
- Terraform 1.11 or later, and `pip install "aetherdeploy[aws]"`.

### From GitHub, without stored keys

```bash
aetherdeploy github init --test-account 111111111111 --prod-account 222222222222
```

It needs [`gh`](https://cli.github.com) signed in, and two AWS accounts: one for `feature` and `integration`, and another
for `release`, `hotfix` and `prod`. It writes the workflows and the AWS permissions of your repository, and changes nothing
in AWS nor in GitHub. The steps a person takes once are in `.github/aetherdeploy/README.md`.

- A pull request gets its own environment, with its address in a comment, and closing it destroys the environment.
- Each environment has its own permission, which reaches nothing of another. Calculating a plan has a different one, which
  cannot apply it. A pull request from a fork gets none.
- From then on, a deployment with credentials of the wrong account stops, also from your computer.
- It does not replace a workflow that somebody changed, unless you add `--overwrite`.

### In a script

With `--non-interactive` it never asks: when a decision is missing, it ends with an error. The last line it prints, and
`--result-file`, are a JSON result with the address, the version and the plan.

### What a server gets on AWS

- **Address:** `https://….cloudfront.net`, with no domain to buy. HTTP is redirected to HTTPS. The balancer has no public
  address. CloudFront does not support gRPC here, and the application sees HTTP: read `CloudFront-Forwarded-Proto`.
- **Image:** the one just built, by digest.
- **Database:** `DATABASE_URL`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` and `DB_PASSWORD`. The password lives in
  Secrets Manager, never in Terraform's state. A cache gives `REDIS_URL`, and a queue, `QUEUE_URL`.
- **Logs:** CloudWatch, `/ecs/<project>-<environment>`; 30 days in `prod` and 7 elsewhere.
- **Alarms and dashboard:** `prod`, `release` and `hotfix` have alarms for errors, slow answers, no copy answering, and the
  database, cache and failed messages when the project has them. The result gives the address of their CloudWatch dashboard.
- **Who is told:** only `prod` sends emails, to `AETHER_ALERT_EMAIL`; without it, `prod` is not deployed. AWS first sends that
  address an email to confirm: until somebody accepts it, no alert arrives. The address is not written in the project nor in the
  logs, but it is kept in the Terraform state and in saved plans.
- **A version that gives errors:** after starting it, ECS watches the errors for 5 more minutes. If the alarm goes off, it puts the
  previous version back and the deployment ends with an error.
- **Rollback:** a version that does not become healthy gives way to the previous one, and the deployment ends with an
  error. Database migrations are not undone.

### Destroy

```bash
aetherdeploy destroy --env hotfix   # asks you to type: hotfix
aetherdeploy destroy --env integration --branch release/1.5.0
```

In `prod`, `release` and `hotfix`, the database and the balancer are protected against deletion. The protection is removed
only after you type the name. In `prod` the database also leaves a final snapshot. Container images stay in ECR in every environment.

### Promotion to prod

After validating `release` or `hotfix` you are asked whether to promote it to `prod`. It needs its tag first: merge the
branch into `main` and create `vX.Y.Z` there. Promoting deploys what was just validated, after every check above and
after you approve its plan.

---

## AI cost optimization

The proposal engine runs two passes:

**Pass 1 — Deterministic baseline**  
Service selection matrices pick a default service for each purpose (compute, database, cache, …) based on detected project signals. No LLM needed — instant.

**Pass 2 — LLM optimization** *(single API call)*  
The LLM receives the baseline proposal and the full `SERVICE_ALTERNATIVES` catalog with cost bounds and compatibility rules. It may suggest cheaper options, security notes and a rationale. A suggestion is
applied only if the template of the project can create it, and costs always come from the catalog.

If the LLM is unavailable, the baseline proposal is used unchanged — the agent never blocks.

See [`docs/ai-cost-optimization.md`](docs/ai-cost-optimization.md) for the full catalog structure and how to add alternatives.

---

## Python SDK

```python
from aetherdeploy import AetherDeploy

agent = AetherDeploy(provider="aws")

# Without on_proposal nothing is applied, except in a dry run
async def on_proposal(proposal) -> bool:
    print(f"Estimated cost: {proposal.total_estimated_cost}")
    return input("Deploy? [y/N] ") == "y"

# release, hotfix and prod also need it: the exact plan
async def on_plan(plans) -> bool:
    print(plans["prod"]["summary"])
    return input("Apply it? [y/N] ") == "y"

result = await agent.deploy(
    project="./my-app",
    instruction="deploy to production",
    environments=["prod"],      # required
    on_proposal=on_proposal,
    on_plan=on_plan,
)
print(result.endpoints)

# Destroy needs the exact name of the environment, typed by a person
async def confirm(environment: str) -> str:
    return input(f"Type {environment} to destroy it: ")

await agent.destroy("./my-app", environment="hotfix", confirm=confirm)

# Analyse only (no deployment)
analysis = await agent.analyze(project="./my-app")
print(analysis.primary_language, analysis.architecture)
```

---

## Project structure

```
src/aetherdeploy/
├── agent/
│   ├── graph.py            # LangGraph state machine
│   ├── context.py          # Shared runtime context (_emitter_var)
│   ├── nodes/
│   │   ├── discovery.py    # Project detection
│   │   ├── analysis.py     # Static + LLM stack analysis
│   │   ├── proposal.py     # Architecture proposal + cost optimization
│   │   ├── confirmation.py # HIL checkpoint #1
│   │   ├── generation.py   # Terraform / Docker Compose generation
│   │   ├── execution.py    # terraform apply / docker compose up
│   │   ├── approval.py     # HIL checkpoint: the exact plan
│   │   └── promotion.py    # HIL checkpoint: release or hotfix → prod
│   └── tools/              # Shell, filesystem, GitHub helpers
├── analyzers/
│   ├── detector.py         # Multi-language topology detector
│   ├── llm_enricher.py     # LLM second pass for ambiguous projects
│   ├── python.py           # Python / FastAPI / Django analyzer
│   ├── node.py             # Node.js / Next.js / Express analyzer
│   ├── go.py               # Go analyzer
│   └── java.py             # Java / Spring analyzer
├── providers/
│   ├── aws/                # Service matrices + alternatives catalog
│   ├── gcp/                # GCP service matrices
│   └── azure/              # Azure service matrices
├── github/                 # Workflows and AWS permissions of a repository
├── terraform/
│   ├── generator.py        # Jinja2 template renderer
│   ├── runner.py           # terraform CLI wrapper (streaming)
│   └── templates/          # Per-provider, per-tier .tf.j2 templates
├── llm/
│   ├── anthropic.py        # Claude backend (with prompt caching)
│   └── ollama.py           # Ollama backend (local models)
├── versions.py             # Which branch goes where, and what each version contains
├── cli.py                  # Typer CLI + stream mode
├── cli_nlu.py              # Natural language intent detection
├── cli_credentials.py      # Credential validation (AWS / GCP / Azure)
├── config.py               # Pydantic settings
├── models.py               # Shared dataclasses
├── observability.py        # Structured logging + OpenTelemetry
└── sdk.py                  # Public Python SDK
```

---

## Configuration reference

All settings are prefixed with `AETHER_` and can be set in `.env` or as environment variables.

| Variable | Default | Description |
|----------|---------|-------------|
| `AETHER_LLM_BACKEND` | `ollama` | LLM provider: `ollama` or `anthropic` |
| `AETHER_LLM_MODEL` | `gemma3:1b` | Model name |
| `AETHER_LLM_BASE_URL` | `http://localhost:11434` | Ollama base URL |
| `AETHER_LLM_API_KEY` | — | Anthropic API key |
| `AETHER_LLM_WAIT_FOREVER` | `false` | Retry LLM indefinitely when unavailable |
| `AETHER_DEFAULT_PROVIDER` | `aws` | Cloud provider: `aws`, `gcp`, `azure` |
| `AETHER_DEFAULT_REGION` | `us-east-1` | Default deployment region |
| `AETHER_STATE_BACKEND` | `remote` | Where Terraform's state lives: `remote` (S3) or `local` (this folder) |
| `AETHER_TERRAFORM_BINARY` | `terraform` | Path to the Terraform binary |
| `AETHER_OTEL_ENABLED` | `false` | Enable OpenTelemetry tracing |
| `AETHER_OTEL_ENDPOINT` | `http://localhost:4317` | Where traces go: OTLP over gRPC, or over HTTP when the address has a path |
| `AETHER_ALERT_EMAIL` | — | Who is told when `prod` fails. Environment only, never `.env` |

---

## Optional dependencies

Install only what you need:

```bash
pip install "aetherdeploy[aws]"    # boto3 — AWS credential verification
pip install "aetherdeploy[gcp]"    # google-auth — GCP credential verification
pip install "aetherdeploy[azure]"  # azure-identity — Azure credential verification
pip install "aetherdeploy[otel]"   # opentelemetry-sdk + exporter
pip install "aetherdeploy[all]"    # everything
```

---

## Development

```bash
# Clone and install in editable mode
git clone https://github.com/your-org/aether-deploy
cd aether-deploy
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Run tests
pytest

# Lint
ruff check src/

# Type-check
mypy src/

# Build the TUI
cd cli-ui
npm install
npm run build
```

### Supported stacks

The static analyzer auto-detects:

| Language | Frameworks detected |
|----------|---------------------|
| **Python** | FastAPI, Flask, Django, Celery |
| **Node.js** | Next.js, Express, NestJS, React |
| **Go** | net/http, Gin, Echo |
| **Java** | Spring Boot, Maven, Gradle |
| Any | Dockerfile, Docker Compose |

### Adding a cloud provider alternative

1. Add a `ServiceOption` entry to `providers/aws/services.py` (keep sorted cheapest-first)
2. Ensure the `resource` value is handled in a Jinja2 template
3. Set `requires` / `excludes` constraints
4. Run `aetherdeploy analyze --llm` to validate signal detection

---

## Observability

AetherDeploy writes structured JSON logs to `.aetherdeploy/logs/agent.jsonl`:

```jsonc
{"ts":"2026-04-27T10:23:01+0000","level":"INFO","event":"agent.node.end",
 "node":"analysis_node","duration_ms":312,"profile":"small","llm_used":true}
```

Enable OpenTelemetry to forward spans to Langfuse, Jaeger, or any OTLP-compatible backend:

```ini
AETHER_OTEL_ENABLED=true
AETHER_OTEL_ENDPOINT=https://cloud.langfuse.com/api/public/otel/v1/traces
```

It needs `pip install "aetherdeploy[otel]"`, and says so when it is missing. Each deployment is one trace with its steps, without
the keys of the environment. Credentials of the destination go in the standard `OTEL_EXPORTER_OTLP_HEADERS`. A destination that does
not answer never fails a deployment. The Python SDK does not start the traces: it uses the ones of your application.

---

## Roadmap

- [ ] GCP cost optimization catalog
- [ ] Azure cost optimization catalog
- [ ] Pulumi backend (alongside Terraform)
- [ ] Multi-region deployments
- [ ] Drift detection (`/check` command)
- [ ] Web UI (Next.js)

---

## License

MIT © AetherDeploy contributors
