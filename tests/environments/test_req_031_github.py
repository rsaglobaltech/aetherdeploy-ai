"""REQ-031 — GitHub despliega sin claves guardadas."""
from __future__ import annotations

import json
import re
from fnmatch import fnmatchcase
from types import SimpleNamespace

import pytest
import yaml
from typer.testing import CliRunner

import aetherdeploy.agent.nodes.execution as execution_mod
import aetherdeploy.agent.nodes.guards as guards_mod
import aetherdeploy.github.setup as setup
import aetherdeploy.terraform.state_backend as state_backend
from aetherdeploy.cli import app
from aetherdeploy.models import ArchitectureProposal, ServiceRecommendation
from aetherdeploy.projects import environment_label, project_slug, resource_project
from aetherdeploy.terraform.generator import TerraformGenerator
from safety.conftest import said

TEST, PROD = "111111111111", "222222222222"
YES = {"type": "confirm", "value": True}
TARGET = setup.Target("acme/shop", "repo:acme/shop", {"test": TEST, "prod": PROD}, "a" * 40)
ENVS = ("feature", "integration", "release", "hotfix", "prod")


def proposal(*purposes):
    return ArchitectureProposal(provider="aws", region="us-east-1", services=[
        ServiceRecommendation(service_name=p, purpose=p, justification="", terraform_resource="") for p in purposes])


@pytest.fixture
def shop(tmp_path):
    folder = tmp_path / "shop"
    folder.mkdir()
    (folder / ".env.example").write_text("PAYMENTS_API_KEY=\n", encoding="utf-8")
    return folder


@pytest.fixture
def files(shop):
    return setup.files_for(shop, proposal("compute", "database"), TARGET)


def workflows(files):
    return {name: yaml.safe_load(text) for name, text in files.items() if name.startswith(".github/workflows/")}


def policy(files, role):
    where = "test" if role.startswith(("feature", "integration")) else "prod"
    return json.loads(files[f".github/aetherdeploy/aws/{where}/policies/{role}.json"])


# ---------------------------------------------------------------------------
# IAM, as AWS evaluates it: without a statement that allows it, it is refused
# ---------------------------------------------------------------------------

def allows(policy, action, resource, **context):
    return any(s["Effect"] == "Allow" and _any(s["Action"], action, ignore_case=True) and _any(s["Resource"], resource)
               and _holds(s.get("Condition", {}), context) for s in policy["Statement"])


def _any(patterns, value, ignore_case=False):
    patterns = [patterns] if isinstance(patterns, str) else patterns
    if ignore_case:
        patterns, value = [p.lower() for p in patterns], value.lower()
    return any(fnmatchcase(value, p) for p in patterns)


def _holds(conditions, context):
    for operator, keys in conditions.items():
        for key, wanted in keys.items():
            has = context.get(key.replace(":", "_").replace("/", "_"))
            if operator == "Null":
                if (has is None) != (wanted == "true"):
                    return False
            elif has is None or not (_any(wanted, has) if operator == "StringLike" else has in ([wanted] if isinstance(wanted, str) else wanted)):
                return False
    return True


def arn(service, resource, account=PROD, region="us-east-1"):
    return f"arn:aws:{service}:{region}:{account}:{resource}"


def tagged(env, project="shop"):
    return {"aws_ResourceTag_Project": project, "aws_ResourceTag_Environment": env}


def things_of(env, account=PROD):
    """What changes something of an environment: action, resource and its tags."""
    name = f"shop-{env}"
    return [
        ("rds:DeleteDBCluster", arn("rds", f"cluster:{name}", account), {}),
        ("rds:ModifyDBInstance", arn("rds", f"db:{name}-0", account), {}),
        ("ecs:UpdateService", arn("ecs", f"service/{name}/{name}", account), {}),
        ("ecs:RegisterTaskDefinition", arn("ecs", f"task-definition/{name}:7", account), {}),
        ("sqs:DeleteQueue", arn("sqs", name, account), {}),
        ("secretsmanager:PutSecretValue", arn("secretsmanager", f"secret:shop/{env}/db-password-x", account), {}),
        ("logs:DeleteLogGroup", arn("logs", f"log-group:/ecs/{name}", account), {}),
        ("elasticache:DeleteReplicationGroup", arn("elasticache", f"replicationgroup:{name}", account), {}),
        ("wafv2:DeleteWebACL", arn("wafv2", f"regional/webacl/{name}/1", account), {}),
        ("wafv2:AssociateWebACL", arn("elasticloadbalancing", f"loadbalancer/app/{name}/1", account), {}),
        ("s3:PutObject", f"arn:aws:s3:::{name}-site-{account}/index.html", {}),
        ("s3:PutObject", f"arn:aws:s3:::shop-tfstate-{account}/{env}/terraform.tfstate", {}),
        ("ec2:DeleteVpc", arn("ec2", "vpc/vpc-1", account), tagged(env)),
        ("ec2:CreateSubnet", arn("ec2", "vpc/vpc-1", account), tagged(env)),
        ("elasticloadbalancing:DeleteLoadBalancer", arn("elasticloadbalancing", f"loadbalancer/app/{name}/1", account), tagged(env)),
        ("cloudfront:UpdateDistribution", f"arn:aws:cloudfront::{account}:distribution/E1", tagged(env)),
        ("application-autoscaling:DeregisterScalableTarget", arn("application-autoscaling", "scalable-target/1", account), tagged(env)),
        ("iam:DeleteRole", f"arn:aws:iam::{account}:role/{name}-app", {}),
        ("iam:PassRole", f"arn:aws:iam::{account}:role/{name}-app", {"iam_PassedToService": "ecs-tasks.amazonaws.com"}),
    ]


# ---------------------------------------------------------------------------
# No stored keys
# ---------------------------------------------------------------------------

def test_no_permanent_keys(files):
    """REQ-031 SCN-031a (Sin claves): ni los workflows ni lo que piden configurar tienen claves de AWS."""
    everything = "\n".join(files.values())
    for forbidden in ("AWS_ACCESS_KEY", "AWS_SECRET", "aws-access-key", "aws-secret", "aws_iam_access_key", "aws_iam_user"):
        assert forbidden.lower() not in everything.lower(), forbidden
    asked = set(re.findall(r"secrets\.(\w+)", everything))
    assert asked == {f"AETHER_SECRET_VALUE_{env.upper()}_PAYMENTS_API_KEY" for env in ENVS} | {"AETHER_ALERT_EMAIL"}


def test_every_login_is_a_role_of_its_environment(files):
    """REQ-031 SCN-031a: cada permiso es de su repositorio, su entorno y su cuenta."""
    seen = set()
    for name, workflow in workflows(files).items():
        for job in workflow["jobs"].values():
            for step in job["steps"]:
                if "configure-aws-credentials" in step.get("uses", ""):
                    assert job["permissions"]["id-token"] == "write" and job["environment"]
                    seen.add(step["with"]["role-to-assume"])
    assert f"arn:aws:iam::{TEST}:role/aetherdeploy-shop-feature" in seen
    assert f"arn:aws:iam::{TEST}:role/aetherdeploy-shop-integration" in seen
    assert f"arn:aws:iam::{PROD}:role/aetherdeploy-shop-${{{{ inputs.environment }}}}" in seen
    test, prod = (files[f".github/aetherdeploy/aws/{where}/main.tf"] for where in ("test", "prod"))
    assert '"repo:acme/shop:environment:${each.value.environment}"' in prod
    assert f'allowed_account_ids = ["{TEST}"]' in test and f'allowed_account_ids = ["{PROD}"]' in prod
    roles = {where: set(re.findall(r'"aetherdeploy-shop-([\w-]+)" += \{', text)) for where, text in (("test", test), ("prod", prod))}
    assert roles == {"test": {"feature", "integration"},
                     "prod": {"release", "hotfix", "prod", "release-plan", "hotfix-plan", "prod-plan"}}


def test_the_permission_uses_the_identity_github_gives(shop):
    """REQ-031: los repositorios nuevos se identifican con sus números."""
    subject = "repo:acme@12/shop@34"
    files = setup.files_for(shop, proposal("compute"), setup.Target("acme/shop", subject, TARGET.accounts, TARGET.commit))
    assert f'"{subject}:environment:' in files[".github/aetherdeploy/aws/prod/main.tf"]


@pytest.mark.parametrize("answer, expected", [
    ({"use_default": True, "sub_claim_prefix": "repo:acme/shop"}, "repo:acme/shop"),
    ({"use_default": True, "sub_claim_prefix": "repo:acme@1/shop@2"}, "repo:acme@1/shop@2"),
    ({"use_default": False, "sub_claim_prefix": "repo:acme/shop"}, None),
    ({"use_default": True, "sub_claim_prefix": "repo:*"}, None),
    ({"use_default": True}, None),
])
def test_the_identity_comes_from_github(answer, expected, monkeypatch):
    """REQ-031"""
    monkeypatch.setattr(setup.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=json.dumps(answer), stderr=""))
    if expected:
        assert setup.subject_of("acme/shop") == expected
    else:
        with pytest.raises(setup.SetupError):
            setup.subject_of("acme/shop")


def test_everything_that_runs_is_pinned(files):
    """REQ-031 SCN-031a: una etiqueta puede cambiar de código."""
    for workflow in workflows(files).values():
        for job in workflow["jobs"].values():
            for step in job["steps"]:
                assert "uses" not in step or re.search(r"@[0-9a-f]{40}$", step["uses"]), step
    assert f"aetherdeploy-ai@{'a' * 40}" in files[".github/workflows/aetherdeploy-plan.yml"]


def test_what_a_person_writes_never_reaches_a_shell_as_code(files):
    """REQ-031 SCN-031b: el nombre de una rama no puede ejecutar nada."""
    for workflow in workflows(files).values():
        for job in workflow["jobs"].values():
            for step in job["steps"]:
                assert "${{" not in step.get("run", ""), step


# ---------------------------------------------------------------------------
# Forks
# ---------------------------------------------------------------------------

def test_a_fork_gets_nothing(files):
    """REQ-031 SCN-031b (Un pull request de un fork): no obtiene acceso ni despliega."""
    same = "github.event.pull_request.head.repo.full_name == github.repository"
    for name, workflow in workflows(files).items():
        events = workflow[True]  # YAML reads "on" as true
        assert "pull_request_target" not in events and "workflow_run" not in events
        assert workflow["permissions"] == {"contents": "read"}
        if "pull_request" not in events:
            continue
        for job in workflow["jobs"].values():
            open_to_forks = same not in job["if"]
            text = json.dumps(job)
            if open_to_forks:
                assert "permissions" not in job and "environment" not in job
                for gives in ("configure-aws-credentials", "secrets.", "github.token", " deploy ", " destroy "):
                    assert gives not in text, gives
            else:
                assert "||" not in job["if"].split(same)[0]


# ---------------------------------------------------------------------------
# What each permission reaches
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("env", ["release", "hotfix", "prod"])
def test_calculating_cannot_apply(files, env):
    """REQ-031 SCN-031c (Calcular no permite aplicar): el permiso del plan no puede cambiar el entorno."""
    plan = policy(files, f"{env}-plan")
    for target in ("release", "hotfix", "prod"):
        for action, resource, context in things_of(target):
            assert not allows(plan, action, resource, **context), action
    store = f"arn:aws:s3:::shop-tfstate-{PROD}"
    assert allows(plan, "s3:PutObject", f"{store}/plans/{env}/x.zip")
    assert allows(plan, "s3:PutObject", f"{store}/{env}/terraform.tfstate.tflock")
    assert not allows(plan, "s3:PutObject", f"{store}/releases/validated/x.json")
    assert allows(plan, "ecr:PutImage", arn("ecr", f"repository/shop/{env}")) is (env != "prod")


@pytest.mark.parametrize("env", ENVS)
def test_an_environment_changes_itself(files, env):
    """REQ-031"""
    account = TEST if env in ("feature", "integration") else PROD
    label = {"feature": "feature-0a1b2c3d", "integration": "integration-1-5-0"}.get(env, env)
    for action, resource, context in things_of(label, account):
        assert allows(policy(files, env), action, resource, **context), action


@pytest.mark.parametrize("env", ENVS)
def test_an_environment_can_be_created(files, env):
    """REQ-031: con lo que AWS dice en cada petición de crear, que todavía no tiene etiquetas del recurso."""
    account = TEST if env in ("feature", "integration") else PROD
    label = {"feature": "feature-1", "integration": "integration-1-5-0"}.get(env, env)
    mine, new = policy(files, env), {"aws_RequestTag_Project": "shop", "aws_RequestTag_Environment": label}
    for action, resource in (("ec2:CreateVpc", "vpc/*"), ("ec2:CreateSubnet", "subnet/*"), ("ec2:CreateNatGateway", "natgateway/*"),
                             ("ec2:AllocateAddress", "elastic-ip/*"), ("ec2:CreateSecurityGroup", "security-group/*")):
        assert allows(mine, action, arn("ec2", resource, account), **new), action
        assert not allows(mine, action, arn("ec2", resource, account)), action
        assert allows(mine, "ec2:CreateTags", arn("ec2", resource, account), ec2_CreateAction=action.split(":")[1], **new)
    for action in ("cloudfront:CreateVpcOrigin", "cloudfront:TagResource", "elasticloadbalancing:CreateLoadBalancer",
                   "elasticloadbalancing:AddTags", "application-autoscaling:RegisterScalableTarget"):
        assert allows(mine, action, "*", **new), action
    # These say nothing about tags in the list of IAM.
    for action in ("cloudfront:CreateDistribution", "cloudfront:CreateOriginAccessControl", "elasticloadbalancing:SetWebACL",
                   "ecs:DeregisterTaskDefinition"):
        assert allows(mine, action, "*"), action
    for service, resource in (("rds", "cluster-pg:default.aurora-postgresql16"), ("rds", "og:default:aurora-postgresql-16")):
        assert allows(mine, "rds:CreateDBCluster", arn(service, resource, account))


@pytest.mark.parametrize("env, other", [(a, b) for a in ("release", "hotfix", "prod") for b in ("release", "hotfix", "prod") if a != b])
def test_an_environment_cannot_change_another(files, env, other):
    """REQ-031 SCN-031e (Un entorno no puede tocar otro): con el permiso de release no se puede cambiar prod."""
    mine = policy(files, env)
    for action, resource, context in things_of(other):
        assert not allows(mine, action, resource, **context), action
    # Nor make its own what belongs to the other by changing its tags.
    claim = {"aws_RequestTag_Project": "shop", "aws_RequestTag_Environment": env}
    for service, resource, action in (("ec2", "vpc/vpc-1", "ec2:CreateTags"),
                                      ("elasticloadbalancing", "loadbalancer/app/x/1", "elasticloadbalancing:AddTags"),
                                      ("cloudfront", "distribution/E1", "cloudfront:TagResource")):
        assert not allows(mine, action, arn(service, resource), **claim, **tagged(other)), action
        assert not allows(mine, action, arn(service, resource), aws_ResourceTag_Environment=other, **claim), action


@pytest.mark.parametrize("env", ["release", "hotfix"])
def test_a_mirror_only_reads_what_it_copies(files, env):
    """REQ-031 SCN-031e"""
    mine = policy(files, env)
    assert allows(mine, "rds:RestoreDBClusterToPointInTime", arn("rds", "cluster:shop-prod"))
    assert not allows(mine, "secretsmanager:GetSecretValue", arn("secretsmanager", "secret:shop/prod/db-password-x"))
    assert not allows(mine, "s3:GetObject", f"arn:aws:s3:::shop-tfstate-{PROD}/prod/terraform.tfstate")
    assert not allows(mine, "s3:PutObject", f"arn:aws:s3:::shop-tfstate-{PROD}/releases/prod.json")


@pytest.mark.parametrize("env", ENVS)
def test_no_role_can_give_itself_more(files, env):
    """REQ-031 SCN-031e: lo que crea un entorno nunca pasa del límite de su aplicación."""
    account = TEST if env in ("feature", "integration") else PROD
    mine, label = policy(files, env), {"feature": "feature-1", "integration": "integration-1-5-0"}.get(env, env)
    role = f"arn:aws:iam::{account}:role/shop-{label}-app"
    limit = f"arn:aws:iam::{account}:policy/aetherdeploy-shop-{env}-app"
    for action in ("iam:CreateRole", "iam:PutRolePolicy", "iam:AttachRolePolicy"):
        assert allows(mine, action, role, iam_PermissionsBoundary=limit)
        assert not allows(mine, action, role), action
        assert not allows(mine, action, f"arn:aws:iam::{account}:role/aetherdeploy-shop-{env}", iam_PermissionsBoundary=limit)
    for action in ("iam:DeleteRolePermissionsBoundary", "iam:UpdateAssumeRolePolicy"):
        assert not allows(mine, action, role, iam_PermissionsBoundary=limit)
    assert not allows(mine, "iam:CreatePolicyVersion", limit)
    most = policy(files, f"{env}-app")
    assert not any(allows(most, a, r, **c) for a, r, c in things_of("prod"))


def test_policies_fit_in_iam(files):
    """REQ-031: AWS admite 10.240 caracteres en un rol y 6.144 en un límite."""
    for name, text in files.items():
        if "/policies/" in name:
            size = len(re.sub(r"\s", "", text))
            assert size <= (6144 if name.endswith("-app.json") else 10240), (name, size)


def test_long_names_match_what_is_created(tmp_path):
    """REQ-031: el permiso cubre los nombres que de verdad se crean, y no los de otro proyecto."""
    for name in ("app", "un-poco-mas", "aplicacion-de-reservas-con-un-nombre-muy-largo"):
        folder = tmp_path / name
        folder.mkdir()
        files = setup.files_for(folder, proposal("compute"), TARGET)
        for env, branch in (("integration", "release/1.5.0"), ("integration", "release/10.20.30"), ("feature", "feature/x"), ("release", None)):
            label = environment_label(folder, env, branch)
            project = resource_project(folder, label)
            account = TEST if env != "release" else PROD
            assert allows(policy(files, env), "rds:DeleteDBCluster", arn("rds", f"cluster:{project}-{label}", account)), (name, label)
            assert allows(policy(files, env), "ec2:DeleteVpc", arn("ec2", "vpc/1", account), **tagged(label, project)), (name, label)
        assert max(len(role) for role in re.findall(r"aetherdeploy-[\w-]+", "".join(files.values()))) <= 64


# ---------------------------------------------------------------------------
# Files a person changed
# ---------------------------------------------------------------------------

def test_a_changed_workflow_is_kept(shop, files):
    """REQ-031 SCN-031d (Los workflows ya existen): no sobrescribe sin permiso, y entonces no escribe nada."""
    setup.write(shop, files)
    mine = shop / ".github/workflows/aetherdeploy-plan.yml"
    mine.write_text("name: mine\n", encoding="utf-8")
    other = setup.Target(TARGET.repository, TARGET.subject, TARGET.accounts, "b" * 40)
    newer = setup.files_for(shop, proposal("compute", "database"), other)
    with pytest.raises(setup.SetupError, match="aetherdeploy-plan.yml"):
        setup.write(shop, newer)
    assert mine.read_text(encoding="utf-8") == "name: mine\n"
    assert "b" * 40 not in (shop / ".github/workflows/aetherdeploy-apply.yml").read_text(encoding="utf-8")
    setup.write(shop, newer, overwrite=True)
    assert "b" * 40 in mine.read_text(encoding="utf-8")


def test_an_unchanged_workflow_is_updated(shop, files):
    """REQ-031 SCN-031d"""
    setup.write(shop, files)
    newer = setup.files_for(shop, proposal("compute"), setup.Target(TARGET.repository, TARGET.subject, TARGET.accounts, "b" * 40))
    setup.write(shop, newer)
    assert "b" * 40 in (shop / ".github/workflows/aetherdeploy-apply.yml").read_text(encoding="utf-8")


def test_a_workflow_from_before_is_kept(shop, files):
    """REQ-031 SCN-031d: uno que ya existía, sin constancia de quién lo escribió."""
    mine = shop / ".github/workflows/aetherdeploy-apply.yml"
    mine.parent.mkdir(parents=True)
    mine.write_text("name: mine\n", encoding="utf-8")
    with pytest.raises(setup.SetupError):
        setup.write(shop, files)
    assert [p for p in shop.rglob("*") if p.is_file() and ".github" in str(p)] == [mine]


@pytest.mark.parametrize("change", [{"test": PROD}, {"prod": "123"}, {"prod": "2222-2222-2222"}])
def test_two_real_accounts_are_needed(shop, change):
    """REQ-031"""
    with pytest.raises(setup.SetupError):
        setup.files_for(shop, proposal("compute"), setup.Target("a/b", "repo:a/b", {**TARGET.accounts, **change}, "a" * 40))


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------

def init(folder, *args):
    return CliRunner().invoke(app, ["github", "init", "-p", str(folder), "--test-account", TEST, "--prod-account", PROD,
                                    "--aetherdeploy-commit", "a" * 40, *args])


def test_the_command_prepares_the_repository(repo, monkeypatch):
    """REQ-031 SCN-031a"""
    monkeypatch.setattr(setup, "subject_of", lambda repository: f"repo:{repository}")
    assert init(repo.path).exit_code != 0 and not (repo.path / ".github").exists()  # no remote
    repo("remote", "add", "origin", "git@github.com:acme/tienda.git")
    result = init(repo.path)
    assert result.exit_code == 0, result.output
    assert "repo:acme/tienda:environment" in (repo.path / ".github/aetherdeploy/aws/prod/main.tf").read_text(encoding="utf-8")
    assert "README.md" in result.output
    workflow = repo.path / ".github/workflows/aetherdeploy-plan.yml"
    workflow.write_text("mine", encoding="utf-8")
    assert init(repo.path).exit_code != 0 and workflow.read_text(encoding="utf-8") == "mine"
    assert init(repo.path, "--overwrite").exit_code == 0 and workflow.read_text(encoding="utf-8") != "mine"


def test_github_only_reads_workflows_at_the_root(repo, monkeypatch):
    """REQ-031"""
    monkeypatch.setattr(setup, "subject_of", lambda repository: f"repo:{repository}")
    repo("remote", "add", "origin", "https://github.com/acme/tienda")
    (repo.path / "api").mkdir()
    result = init(repo.path / "api")
    assert result.exit_code != 0 and not (repo.path / "api" / ".github").exists()


def test_the_name_of_the_project_does_not_depend_on_the_folder(shop, files, tmp_path):
    """REQ-031: en GitHub la carpeta se llama como el repositorio."""
    setup.write(shop, files)
    elsewhere = shop.rename(tmp_path / "otro-nombre")
    assert project_slug(elsewhere) == "shop"


# ---------------------------------------------------------------------------
# The wrong account
# ---------------------------------------------------------------------------

@pytest.fixture
def two_accounts(repo, monkeypatch):
    """The project has its accounts; the function returned says which one the credentials are of."""
    setup.write(repo.path, setup.files_for(repo.path, proposal("compute"), TARGET))
    repo("add", "-A")
    repo("commit", "-qm", "github")
    return lambda account: monkeypatch.setattr(state_backend, "account_id", lambda: account)


@pytest.mark.parametrize("found", [PROD, None])
def test_the_wrong_account_stops_a_deployment(repo, two_accounts, cloud, talk, found):
    """REQ-031 SCN-031f (La cuenta equivocada): feature con credenciales de la cuenta de prod."""
    two_accounts(found)
    repo.branch("feature/a", "main")
    replies = said(talk("deploy to feature", YES, YES))
    assert "feature" in replies and TEST in replies
    assert cloud.controls == [] and cloud.builds == [] and cloud.applied == {}
    assert not (repo.path / ".aetherdeploy").exists()


def test_the_right_account_deploys(repo, two_accounts, cloud, talk):
    """REQ-031 SCN-031f"""
    two_accounts(TEST)
    repo.branch("feature/a", "main")
    talk("deploy to feature", YES, YES)
    [label] = cloud.applied
    main_tf = (repo.path / ".aetherdeploy" / "terraform" / label / "main.tf").read_text(encoding="utf-8")
    assert f'permissions_boundary = "arn:aws:iam::{TEST}:policy/aetherdeploy-' in main_tf and "-feature-app" in main_tf


@pytest.mark.parametrize("args", [["--closed-branch", "feature/a"], ["--confirm", "feature"]])
def test_the_wrong_account_stops_a_destruction(repo, two_accounts, terraform, args):
    """REQ-031 SCN-031f"""
    two_accounts(PROD)
    (repo.path / ".aetherdeploy" / "terraform").mkdir(parents=True, exist_ok=True)
    result = CliRunner().invoke(app, ["destroy", "-p", str(repo.path), "--env", "feature", *args])
    assert result.exit_code != 0 and terraform.calls == []


@pytest.mark.parametrize("text", ["{", "[]", '{"accounts": {"feature": "12"}}', '{"accounts": {}}'])
def test_broken_settings_are_not_no_settings(repo, two_accounts, text):
    """REQ-031 SCN-031f"""
    two_accounts(TEST)
    (repo.path / ".github/aetherdeploy/settings.json").write_text(text, encoding="utf-8")
    assert guards_mod.why_not_this_account(repo.path, "feature")
    assert guards_mod.why_not_this_account(repo.path, "local") is None


def test_the_application_receives_its_limit(shop):
    """REQ-031: sin el límite, AWS no dejaría crear sus roles."""
    limit = f"arn:aws:iam::{PROD}:policy/aetherdeploy-shop-prod-app"
    text = TerraformGenerator().generate(proposal("compute", "networking"), "shop", environment="prod", permissions_boundary=limit)["main.tf"]
    assert text.count("aws_iam_role\" ") == text.count(f'permissions_boundary = "{limit}"') == 2
    assert "permissions_boundary" not in TerraformGenerator().generate(proposal("compute", "networking"), "shop")["main.tf"]


# ---------------------------------------------------------------------------
# Destroying the integration of a release from main
# ---------------------------------------------------------------------------

def test_the_integration_of_a_release_can_be_named(repo, terraform, monkeypatch):
    """REQ-031: el workflow de destruir se lanza desde main."""
    monkeypatch.setattr(execution_mod, "_write_for_destroy", lambda path, env, branch, folder: folder.mkdir(parents=True) and None)
    (repo.path / ".aetherdeploy" / "terraform").mkdir(parents=True)
    destroy = ["destroy", "-p", str(repo.path), "--env", "integration", "--confirm", "integration"]
    for wrong in ([], ["--branch", "main"], ["--branch", "feature/a"], ["--branch", "hotfix/1.5.0"]):
        assert CliRunner().invoke(app, [*destroy, *wrong]).exit_code != 0
        assert terraform.calls == []
    result = CliRunner().invoke(app, [*destroy, "--branch", "release/1.5.0"])
    assert result.exit_code == 0, result.output
    assert terraform.ran("destroy") == ["integration-1-5-0"]


def test_the_image_scanner_is_the_published_one(files):
    """REQ-036 SCN-036d: los workflows que construyen o vuelven a publicar una imagen instalan su escáner, por su SHA-256."""
    for name in ("pull-request", "integration", "plan"):
        text = files[f".github/workflows/aetherdeploy-{name}.yml"]
        assert "anchore/grype/releases/download/v0.124.0/" in text and re.search(r"echo \"[0-9a-f]{64}  .*sha256sum --check", text), name


def test_the_plan_of_prod_reads_the_validated_image(files):
    """REQ-036 SCN-036c: la lee para analizarla otra vez, y no puede cambiarla."""
    plan = json.loads(files[".github/aetherdeploy/aws/prod/policies/prod-plan.json"])
    for env in ("release", "hotfix"):
        image = arn("ecr", f"repository/shop/{env}")
        assert allows(plan, "ecr:BatchGetImage", image) and allows(plan, "ecr:GetDownloadUrlForLayer", image)
        assert not allows(plan, "ecr:PutImage", image)
    assert allows(plan, "ecr:GetAuthorizationToken", "*")
