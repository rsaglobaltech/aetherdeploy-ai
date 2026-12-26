"""Generates the workflows of a project and the AWS permissions they need."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

import jinja2

from ..analyzers.detector import ProjectDetector
from ..models import PROFILE_NANO
from ..projects import SETTINGS_FILE, project_slug, resource_project
from ..providers.aws.provider import AWSProvider
from ..providers.aws.registry import derive_repository_name
from ..providers.aws.site import compiles
from ..secrets.external import ALERT_EMAIL, external_keys, variable_for
from ..versions import MAIN_BRANCHES, GitError, git
from .permissions import ACCOUNT_OF, WITH_PLAN, Scope, boundary_arn, boundary_policy, deploy_policy, plan_policy, role_prefix

_FOLDER = ".github/aetherdeploy"
_MANIFEST = f"{_FOLDER}/generated.json"
_WORKFLOWS = ("pull-request", "integration", "plan", "apply", "destroy")
_SOURCE = "https://github.com/rsaglobaltech/aetherdeploy-ai"
_TERRAFORM, _CHECKOV = "1.11.2", "3.4.17"
_GRYPE = ("0.124.0", "eac3d7bfde660dcf286c32da3e470e1dd957fe5fe31bf4b32967587b35fb28fe")  # and the SHA-256 of its Linux package

# Each action by commit: a tag can move to other code.
_ACTIONS = {
    "checkout": "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1",
    "python": "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0",
    "terraform": "hashicorp/setup-terraform@dfe3c3f87815947d99a8997f908cb6525fc44e9e # v4.0.1",
    "login": "aws-actions/configure-aws-credentials@789683517d297d8e6dae7a179e3ab5483a61a739 # v6.3.3",
}


class SetupError(RuntimeError):
    """The project cannot be prepared, said for the person."""


@dataclass(frozen=True)
class Target:
    repository: str           # owner/name
    subject: str              # how GitHub identifies it: repo:owner/name, or with its numbers
    accounts: dict[str, str]  # test and prod
    commit: str               # of AetherDeploy


def init(project: Path, accounts: dict[str, str], repository: str | None, commit: str | None, overwrite: bool) -> list[str]:
    """Writes everything the repository needs and returns the names of the files."""
    try:
        root = Path(git(project, "rev-parse", "--show-toplevel")).resolve()
    except GitError as exc:
        raise SetupError("This folder is not a Git repository.") from exc
    if root != project.resolve():
        raise SetupError(f"GitHub only runs the workflows at the root of a repository. Run it in {root}.")
    repository = repository or repository_of(project)
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repository):
        raise SetupError("The repository must be owner/name.")
    commit = commit or own_commit()
    if commit is None:
        raise SetupError("This AetherDeploy was not installed from a published commit. "
                         "Say which one the workflows install with --aetherdeploy-commit.")
    topology = ProjectDetector().detect_topology(project)
    proposal = AWSProvider().recommend_architecture(topology.as_project_analysis(), list(ACCOUNT_OF), topology=topology)
    target = Target(repository, subject_of(repository), accounts, commit)
    files = files_for(project, proposal, target)
    write(project, files, overwrite)
    return [*files, _MANIFEST]


# ---------------------------------------------------------------------------
# What GitHub and Git know
# ---------------------------------------------------------------------------

def repository_of(project: Path) -> str:
    try:
        url = git(project, "remote", "get-url", "origin")
    except GitError as exc:
        raise SetupError("The project has no remote 'origin'. Say which repository it is with --repo owner/name.") from exc
    match = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
    if not match:
        raise SetupError("The remote 'origin' is not in GitHub. Say which repository it is with --repo owner/name.")
    return match.group(1)


def subject_of(repository: str) -> str:
    """The identity GitHub gives to the repository: newer ones carry their numbers."""
    try:
        done = subprocess.run(["gh", "api", f"repos/{repository}/actions/oidc/customization/sub"],
                              capture_output=True, text=True, encoding="utf-8", timeout=30, stdin=subprocess.DEVNULL)
        answer = json.loads(done.stdout) if done.returncode == 0 else {}
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        raise SetupError(f"Could not ask GitHub how it identifies {repository}: {exc}. Install gh and run gh auth login.") from exc
    if not answer:
        raise SetupError(f"Could not ask GitHub how it identifies {repository}: {done.stderr.strip()}")
    if not answer.get("use_default", True):
        raise SetupError(f"{repository} has a customized OIDC identity, and these permissions expect the default one.")
    prefix = answer.get("sub_claim_prefix") or ""
    if not re.fullmatch(r"repo:[\w.-]+(@\d+)?/[\w.-]+(@\d+)?", prefix):
        raise SetupError(f"GitHub did not say how it identifies {repository}.")
    return prefix


def own_commit() -> str | None:
    """The commit of the AetherDeploy that is running, if GitHub can install exactly that."""
    try:
        direct = json.loads(metadata.distribution("aetherdeploy").read_text("direct_url.json") or "{}")
        if commit := direct.get("vcs_info", {}).get("commit_id"):
            return commit
    except (metadata.PackageNotFoundError, json.JSONDecodeError):
        pass
    source = Path(__file__).resolve().parents[3]
    try:
        commit = git(source, "rev-parse", "HEAD")
        published = git(source, "branch", "--remotes", "--contains", commit)
        if (source / "pyproject.toml").exists() and published and not git(source, "status", "--porcelain", "--", "src"):
            return commit
    except GitError:
        pass
    return None


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

def files_for(project: Path, proposal, target: Target) -> dict[str, str]:
    """Every generated file, by its path in the project."""
    accounts = target.accounts
    for name, account in accounts.items():
        if not re.fullmatch(r"\d{12}", account):
            raise SetupError(f"The {name} account must be the 12 digits of an AWS account.")
    if accounts["test"] == accounts["prod"]:
        raise SetupError("feature and integration need another AWS account than release, hotfix and prod.")
    if not re.fullmatch(r"[0-9a-f]{40}", target.commit):
        raise SetupError("AetherDeploy is installed by commit: give its 40 characters with --aetherdeploy-commit.")

    slug, provider = project_slug(project), AWSProvider()
    region, prefix = provider.region, role_prefix(slug)
    keys = [key.name for key in external_keys(project, proposal)]
    static = getattr(getattr(proposal, "metadata", None), "profile", None) == PROFILE_NANO
    scopes = {env: _scope(env, project, accounts[where], provider) for env, where in ACCOUNT_OF.items()}

    context = {
        "slug": slug, "region": region, "accounts": accounts, "subject": target.subject, "commit": target.commit,
        "repository": target.repository, "actions": _ACTIONS, "role_prefix": prefix,
        "install": _install(target.commit), "scanner": _scanner(static), "terraform": _terraform(),
        "compile": _compile() if static and compiles(project) else "",
        "login": lambda account, role: _login(prefix, region, accounts.get(account, "${{ env.ACCOUNT }}"), role),
        "keys": lambda envs: "\n".join(f"          {name}: ${{{{ secrets.{name} }}}}"
                                       for env in envs for name in (variable_for(key, env) for key in keys)),
        "limits": _limits(_main_of(project)),
        "alert_email": ALERT_EMAIL,
        "secrets": _secrets(keys),
    }
    files = {f".github/workflows/aetherdeploy-{name}.yml": _render(f"aetherdeploy-{name}.yml.j2", context) for name in _WORKFLOWS}
    files[f"{_FOLDER}/README.md"] = _render("README.md.j2", context)
    files[SETTINGS_FILE] = _json({"name": slug, "accounts": {env: accounts[where] for env, where in ACCOUNT_OF.items()}})

    for where, account in accounts.items():
        envs = [env for env, its in ACCOUNT_OF.items() if its == where]
        roles = [{"name": f"{prefix}-{env}", "github": env, "policy": env} for env in envs]
        roles += [{"name": f"{prefix}-{env}-plan", "github": f"{env}-plan", "policy": f"{env}-plan"} for env in envs if env in WITH_PLAN]
        width = max(len(role["name"]) for role in roles) + 2
        roles = [{**role, "quoted": f'"{role["name"]}"'.ljust(width)} for role in roles]
        folder = f"{_FOLDER}/aws/{where}"
        files[f"{folder}/main.tf"] = _render("account.tf.j2", {
            **context, "account": account, "environments": envs, "roles": roles, "bucket": scopes[envs[0]].bucket,
            "repositories": [derive_repository_name(slug, env) for env in envs if env != "prod"]})
        files[f"{folder}/.gitignore"] = ".terraform/\n*.tfstate\n*.tfstate.*\n"
        for env in envs:
            files[f"{folder}/policies/{env}.json"] = _json(deploy_policy(scopes[env]))
            files[f"{folder}/policies/{env}-app.json"] = _json(boundary_policy(scopes[env]))
            if env in WITH_PLAN:
                files[f"{folder}/policies/{env}-plan.json"] = _json(plan_policy(scopes[env]))
    return files


def write(project: Path, files: dict[str, str], overwrite: bool = False) -> None:
    """Writes everything, or nothing when a person changed something of it."""
    try:
        before = json.loads((project / _MANIFEST).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        before = {}
    changed = []
    for name, content in files.items():
        path = project / name
        if path.exists() and _digest(path.read_text(encoding="utf-8")) not in (before.get(name), _digest(content)):
            changed.append(name)
    if changed and not overwrite:
        raise SetupError("Somebody changed these files, so nothing was written:\n"
                         + "\n".join(f"  {name}" for name in changed)
                         + "\nTo replace them and lose those changes, run it again with --overwrite.")
    for name, content in {**files, _MANIFEST: _json({n: _digest(c) for n, c in files.items()})}.items():
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _secrets(keys: list[str]) -> dict[str, list[str]]:
    """What a person writes in each environment of GitHub."""
    asked = {github: [variable_for(key, env) for key in keys] for env in ACCOUNT_OF
             for github in ([env, f"{env}-plan"] if env in WITH_PLAN else [env])}
    asked["prod-plan"].append(ALERT_EMAIL)  # the plan keeps it for whoever applies it
    return {github: names for github, names in asked.items() if names}


def _scope(env: str, project: Path, account: str, provider: AWSProvider) -> Scope:
    slug = project_slug(project)
    return Scope(
        env=env, slug=slug, project=_project_in_names(project, env),
        label=f"{env}-*" if env in ("feature", "integration") else env,
        account=account, region=provider.region, boundary=boundary_arn(slug, env, account),
        bucket=provider.get_terraform_backend_config(env, slug, account)["bucket"],
        prod_name=f"{resource_project(project, 'prod')}-prod",
    )


def _project_in_names(project: Path, env: str) -> str:
    """The project as the names of ``env`` have it, with ``*`` where the length of a version changes it."""
    if env != "integration":
        return resource_project(project, "feature-00000000" if env == "feature" else env)
    shortest, longest = (resource_project(project, f"integration-{v}") for v in ("0-0-0", "999-999-999"))
    if shortest == longest:
        return shortest
    ending = longest[longest.rindex("-"):] if shortest != project_slug(project) else ""
    return f"{longest[:3]}*{ending}"


def _main_of(project: Path) -> str:
    for name in MAIN_BRANCHES:
        try:
            if git(project, "for-each-ref", f"refs/heads/{name}", f"refs/remotes/origin/{name}"):
                return name
        except GitError:
            break
    return "main"


def _limits(main_branch: str) -> dict[str, list[tuple[str, str]]]:
    """Which branches and tags reach each environment of GitHub. The main one destroys what is no longer needed."""
    release, hotfix, main = ("branch", "release/*"), ("branch", "hotfix/*"), ("branch", main_branch)
    return {"integration": [release, main], "release": [release, main], "release-plan": [release],
            "hotfix": [hotfix, main], "hotfix-plan": [hotfix], "prod": [("tag", "v*")], "prod-plan": [("tag", "v*")]}


def _install(commit: str) -> str:
    return f"""      - uses: {_ACTIONS["python"]}
        with:
          python-version: '3.12'
      - name: Install AetherDeploy
        run: pipx install "aetherdeploy[aws] @ git+{_SOURCE}@{commit}\""""


def _terraform() -> str:
    return f"""      - uses: {_ACTIONS["terraform"]}
        with:
          terraform_version: {_TERRAFORM}
          terraform_wrapper: false"""


def _scanner(static: bool) -> str:
    policy = f"""      - name: Install the policy scanner
        run: pipx install checkov=={_CHECKOV}"""
    if static:
        return policy  # its files are published, not an image
    version, digest = _GRYPE
    return f"""{policy}
      - name: Install the image scanner
        run: |
          curl -sSfL -o "$RUNNER_TEMP/grype.tar.gz" https://github.com/anchore/grype/releases/download/v{version}/grype_{version}_linux_amd64.tar.gz
          echo "{digest}  $RUNNER_TEMP/grype.tar.gz" | sha256sum --check
          mkdir -p "$RUNNER_TEMP/bin"
          tar -xzf "$RUNNER_TEMP/grype.tar.gz" -C "$RUNNER_TEMP/bin" grype
          echo "$RUNNER_TEMP/bin" >> "$GITHUB_PATH\""""


def _compile() -> str:
    return """      - name: Compile the site
        run: |
          npm ci
          npm run build"""


def _login(prefix: str, region: str, account: str, role: str) -> str:
    return f"""      - uses: {_ACTIONS["login"]}
        with:
          role-to-assume: arn:aws:iam::{account}:role/{prefix}-{role}
          aws-region: {region}
          role-duration-seconds: 7200"""


def _render(name: str, context: dict) -> str:
    # GitHub already uses {{ }}.
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(Path(__file__).parent / "templates"), undefined=jinja2.StrictUndefined,
        variable_start_string="[[", variable_end_string="]]", block_start_string="[%", block_end_string="%]",
        comment_start_string="[##", comment_end_string="##]", trim_blocks=True, keep_trailing_newline=True)
    text = env.get_template(name).render(**context)
    return re.sub(r"\n{3,}", "\n\n", text)


def _json(value) -> str:
    return json.dumps(value, indent=2) + "\n"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
