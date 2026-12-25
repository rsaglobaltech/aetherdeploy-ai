"""REQ-032 — Release y hotfix son un espejo de prod."""
from __future__ import annotations

import json
import re

import pytest
from typer.testing import CliRunner

import aetherdeploy.providers.aws.mirror as mirror
from aetherdeploy.cli import app
from aetherdeploy.terraform.generator import TerraformGenerator
from cloud.conftest import WITH_DATABASE, WITH_SERVER, block, generate, propose
from safety.conftest import generated, said

YES = {"type": "confirm", "value": True}
CLUSTER = 'resource "aws_rds_cluster" "main"'
MIRROR_KEY = "AETHER_SECRET_VALUE_RELEASE_PAYMENTS_API_KEY"


@pytest.fixture
def databases(monkeypatch) -> set[str]:
    """Clusters that exist in the account."""
    there: set[str] = set()
    monkeypatch.setattr(mirror, "database_exists", lambda name, region: name in there)
    return there


@pytest.mark.parametrize("env", ["release", "hotfix"])
@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_032a_the_same_infrastructure(profile, env):
    """REQ-032 SCN-032a"""
    def shape(text: str) -> list[str]:
        """Without what is allowed to differ: how long it keeps what is temporary."""
        temporary = r"retention_in_days|recovery_window_in_days|# Project|# Generated|ignore_changes = \[restore|# Deploying again"
        return [line for line in text.replace(f'"{env}"', '"prod"').splitlines() if line.strip() and not re.search(temporary, line)]
    assert shape(generate(profile, env)) == shape(generate(profile, "prod"))


@pytest.mark.parametrize("profile", WITH_DATABASE)
def test_scn_032b_a_copy_that_does_not_change_prod(profile):
    """REQ-032 SCN-032b"""
    copy = TerraformGenerator().generate(propose(profile), "shop", "release", copy_of="shop-prod")["main.tf"]
    cluster = block(copy, CLUSTER)
    assert re.search(r'source_cluster_identifier\s+= "shop-prod"', cluster) and re.search(r'restore_type\s+= "copy-on-write"', cluster)
    assert re.search(r"master_password_wo\s+= ephemeral", cluster), "its password is not the one of prod"
    assert copy.count("shop-prod") == 1, "prod is only the source of the copy"
    assert "restore_to_point_in_time {" not in generate(profile, "prod")


@pytest.fixture
def release(repo, databases, cloud, monkeypatch, talk):
    """A project with a database, on its open release; returns what it generates."""
    from aetherdeploy.agent.nodes import proposal as proposal_mod
    real = proposal_mod.proposal_node

    async def with_database(state):
        return {**await real(state), "architecture_proposal": propose("small", ["has-database"])}
    monkeypatch.setattr("aetherdeploy.agent.graph.proposal_node", with_database)
    import aetherdeploy.agent.graph as graph_mod
    from aetherdeploy.agent.nodes.secrets import secrets_node
    monkeypatch.setattr(graph_mod, "secrets_node", secrets_node)
    repo("switch", "-q", "release/1.5.0")

    def deploy(env: str = "release") -> tuple[str, str]:
        told = said(talk(f"deploy to {env}", YES, YES))
        file = repo.path / ".aetherdeploy" / "terraform" / env / "main.tf"
        return told, file.read_text(encoding="utf-8") if file.exists() else ""
    deploy.name = lambda env: resource(repo.path, env)
    deploy.repo = repo
    return deploy


def resource(path, env: str) -> str:
    from aetherdeploy.projects import resource_project
    return f"{resource_project(path, env)}-{env}"


def test_scn_032b_release_copies_prod(release, databases):
    """REQ-032 SCN-032b"""
    databases.add(release.name("prod"))
    told, main_tf = release()
    assert f'"{release.name("prod")}"' in block(main_tf, CLUSTER) and "temporary copy" in told

    # Deploying again does not replace its database.
    databases.add(release.name("release"))
    told, main_tf = release()
    assert "keeps the data" in told and "ignore_changes = [restore_to_point_in_time]" in block(main_tf, CLUSTER)


def test_scn_032c_the_first_version(release):
    """REQ-032 SCN-032c"""
    told, main_tf = release()
    assert "created empty" in told and "restore_to_point_in_time {" not in main_tf


def test_scn_032c_not_knowing_is_not_empty(release, monkeypatch, cloud):
    """REQ-032 SCN-032c"""
    def denied(name, region):
        raise RuntimeError("AccessDenied")
    monkeypatch.setattr(mirror, "database_exists", denied)
    told, main_tf = release()
    assert "AccessDenied" in told and main_tf == "" and cloud.applied == {}


def test_scn_032d_its_own_keys(release, cloud, monkeypatch):
    """REQ-032 SCN-032d"""
    (release.repo.path / ".env.example").write_text("PAYMENTS_API_KEY=\nDATABASE_URL=\n", encoding="utf-8")
    release.repo.commit("keys")
    monkeypatch.setenv("AETHER_SECRET_VALUE_PAYMENTS_API_KEY", "fake-key-of-prod")
    told, main_tf = release()
    assert "PAYMENTS_API_KEY" in told and MIRROR_KEY in told and "DATABASE_URL" not in told
    assert main_tf == "" and cloud.applied == {} and "fake-key" not in told

    monkeypatch.setenv(MIRROR_KEY, "fake-key-of-release")
    received = watch_keys(cloud, monkeypatch)
    told, main_tf = release()
    assert received == [{"PAYMENTS_API_KEY": "fake-key-of-release"}] * 2, "in the plan and when applying it"
    assert '{ name = "PAYMENTS_API_KEY", valueFrom' in main_tf and "read-app-secrets" in main_tf
    folder = release.repo.path / ".aetherdeploy"
    for file in folder.rglob("*"):
        assert file.is_dir() or b"fake-key" not in file.read_bytes(), file


def watch_keys(cloud, monkeypatch) -> list[dict]:
    import os

    import aetherdeploy.agent.nodes.execution as execution_mod
    received, run = [], execution_mod._terraform._run

    def watch(command, tf_dir):
        if command in ("plan", "apply"):
            received.append(json.loads(os.environ.get("TF_VAR_app_secrets", "{}")))
        return run(command, tf_dir)
    monkeypatch.setattr(execution_mod._terraform, "_run", watch)
    return received


def test_scn_032d_other_environments(repo, monkeypatch):
    """REQ-032 SCN-032d"""
    import os

    from aetherdeploy.secrets.external import external_keys, redact, supplied, value_for
    (repo.path / ".env.example").write_text("PAYMENTS_API_KEY=\nREDIS_URL=\n", encoding="utf-8")
    monkeypatch.setenv("AETHER_SECRET_VALUE_PAYMENTS_API_KEY", "fake-general")
    assert value_for("PAYMENTS_API_KEY", "prod") == value_for("PAYMENTS_API_KEY", "feature") == "fake-general"
    assert value_for("PAYMENTS_API_KEY", "release") is None and value_for("PAYMENTS_API_KEY", "hotfix") is None
    assert [k.name for k in external_keys(repo.path, propose("small"))] == ["PAYMENTS_API_KEY"]
    assert external_keys(repo.path, propose("nano")) == []
    with supplied(repo.path, propose("small"), "prod"):
        assert "fake-general" in os.environ["TF_VAR_app_secrets"]
    assert "TF_VAR_app_secrets" not in os.environ
    assert redact("key fake-general") == "key [REDACTED]"


def test_scn_032e_a_release_and_a_hotfix(repo, talk, cloud, databases):
    """REQ-032 SCN-032e"""
    from .conftest import publish_first
    repo("tag", "-d", "v1.4.0")
    publish_first(repo, talk)
    repo("branch", "-f", "release/1.5.0", "main")
    repo("switch", "-q", "release/1.5.0")
    talk("deploy to release", YES, YES)
    before = (repo.path / ".aetherdeploy/terraform/release/main.tf").read_bytes()
    count = cloud.controls.count("terraform apply:release")
    repo.branch("hotfix/1.4.1", "main")
    repo.commit("fix")
    talk("deploy to hotfix", YES, YES)
    assert "hotfix" in cloud.applied and cloud.controls.count("terraform apply:release") == count
    assert (repo.path / ".aetherdeploy/terraform/release/main.tf").read_bytes() == before
    assert {"hotfix", "release", "prod"} <= set(generated(repo.path))


@pytest.mark.parametrize("env", ["release", "hotfix"])
def test_scn_032f_the_copy_goes_with_the_environment(env, repo, terraform):
    """REQ-032 SCN-032f"""
    folder = repo.path / ".aetherdeploy" / "terraform" / env
    folder.mkdir(parents=True)
    (folder / "main.tf").write_text(generate("small", env), encoding="utf-8")
    assert re.search(r'skip_final_snapshot\s+= var\.environment != "prod"', generate("small", env))
    terraform.created = ["aws_rds_cluster.main", "aws_lb.main"]
    result = CliRunner().invoke(app, ["destroy", "-p", str(repo.path), "--env", env, "--confirm", env])
    assert result.exit_code == 0, result.output
    assert terraform.variables["apply"] == {"deletion_protection": "false"}
    assert terraform.calls and {name for _, name in terraform.calls} == {env}, "prod is not touched"


def test_scn_032f_from_another_machine(repo, terraform, monkeypatch):
    """REQ-032 SCN-032f: solo está el estado, como en GitHub."""
    from types import SimpleNamespace

    import aetherdeploy.agent.nodes.execution as execution_mod
    import aetherdeploy.cli as cli_mod
    asked = []

    class Aws:
        def modify_db_cluster(self, **kwargs):
            asked.append((kwargs["DBClusterIdentifier"], kwargs["DeletionProtection"]))

        def describe_load_balancers(self, Names):
            return {"LoadBalancers": [{"LoadBalancerArn": Names[0]}]}

        def modify_load_balancer_attributes(self, LoadBalancerArn, Attributes):
            asked.append((LoadBalancerArn, Attributes[0]["Value"]))

    monkeypatch.setattr(mirror, "_client", lambda name, region: Aws())
    monkeypatch.setattr(execution_mod, "get_config", lambda: SimpleNamespace(state_backend="remote"))
    monkeypatch.setattr(cli_mod, "get_config", lambda: SimpleNamespace(state_backend="remote"))
    monkeypatch.setattr(execution_mod, "prepare_state", lambda *a: ({"bucket": "b", "key": "k", "region": "us-east-1"}, None))
    terraform.created = ["aws_rds_cluster.main", "aws_lb.main"]
    result = CliRunner().invoke(app, ["destroy", "-p", str(repo.path), "--env", "release", "--confirm", "release"])
    assert result.exit_code == 0, result.output
    name = resource(repo.path, "release")
    assert asked == [(name, False), (name, "false")] and terraform.ran("destroy") == ["release"]


async def test_a_key_of_the_environment_is_not_missing(repo, monkeypatch):
    """REQ-032 SCN-032d: la clave propia de feature la escribe Terraform; no se anuncia que falta."""
    from aetherdeploy.agent.context import _emitter_var
    from aetherdeploy.agent.nodes.secrets import secrets_node
    from aetherdeploy.models import ArchitectureProposal
    from aetherdeploy.projects import terraform_folder

    (repo.path / ".env.example").write_text("PAYMENTS_API_KEY=\n", encoding="utf-8")
    terraform_folder(repo.path, "feature").mkdir(parents=True)
    told: list[str] = []
    token = _emitter_var.set(lambda event: told.append(event.get("content", "")))
    state = {"project_path": str(repo.path), "target_environments": ["feature"], "requested_action": "deploy",
             "architecture_proposal": ArchitectureProposal(provider="aws", region="us-east-1")}
    try:
        await secrets_node(state)
        assert any("PAYMENTS_API_KEY" in text and "empty" in text for text in told)
        told.clear()
        monkeypatch.setenv("AETHER_SECRET_VALUE_FEATURE_PAYMENTS_API_KEY", "own")
        await secrets_node(state)
        assert not any("empty" in text for text in told)
    finally:
        _emitter_var.reset(token)
