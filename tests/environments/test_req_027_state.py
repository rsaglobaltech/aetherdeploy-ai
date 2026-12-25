"""REQ-027 — El estado de cada entorno es privado y no se corrompe."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import aetherdeploy.agent.nodes.generation as generation
import aetherdeploy.terraform.state_backend as state_backend
from aetherdeploy.models import ArchitectureProposal
from aetherdeploy.providers.aws.provider import AWSProvider
from aetherdeploy.terraform.runner import TerraformRunner
from safety.conftest import said

YES = {"type": "confirm", "value": True}


class FakeS3:
    """Buckets of one account: name → keys."""

    def __init__(self, **buckets):
        self.buckets = {name.replace("_", "-"): keys for name, keys in buckets.items()}
        self.hardened: list[str] = []
        self.refuse_hardening = False

    def head_bucket(self, Bucket, ExpectedBucketOwner=None):
        if Bucket not in self.buckets:
            raise RuntimeError("404")

    def head_object(self, Bucket, Key):
        if Key not in self.buckets.get(Bucket, []):
            raise RuntimeError("404")

    def create_bucket(self, Bucket, **_):
        self.buckets[Bucket] = []

    def put_public_access_block(self, Bucket, **_):
        if self.refuse_hardening:
            raise RuntimeError("AccessDenied")
        self.hardened.append(Bucket)

    def __getattr__(self, name):
        return lambda **_: None


@pytest.fixture
def cloud(monkeypatch):
    """Remote state in a fake account."""
    s3 = FakeS3()
    monkeypatch.setattr(generation, "get_config", lambda: SimpleNamespace(state_backend="remote"))
    monkeypatch.setattr(state_backend, "account_id", lambda: "111122223333")
    monkeypatch.setattr(state_backend, "_aws_clients", lambda region: (s3, None))
    return s3


async def generate(project, env="prod"):
    return await generation.generation_node({
        "project_path": str(project), "target_environments": [env],
        "architecture_proposal": ArchitectureProposal(provider="aws", region="us-east-1")})


def test_scn_027a_each_account_has_its_own_store():
    """REQ-027 SCN-027a"""
    one, two = (AWSProvider().get_terraform_backend_config("prod", "shop", account) for account in ("1" * 12, "2" * 12))
    assert one["bucket"] != two["bucket"] and one["key"] == two["key"] == "prod/terraform.tfstate"
    long = AWSProvider().get_terraform_backend_config("prod", "shop" * 30, "1" * 12)["bucket"]
    assert len(long) <= 63 and long.endswith("1" * 12)


async def test_scn_027a_the_store_is_private_and_locked(cloud, project):
    """REQ-027 SCN-027a SCN-027b"""
    result = await generate(project)
    assert result["current_step"] == "generation_done"
    folder = project / ".aetherdeploy" / "terraform" / "prod"
    main_tf, backend = ((folder / name).read_text(encoding="utf-8") for name in ("main.tf", "backend.hcl"))
    assert "use_lockfile" in main_tf and "dynamodb" not in main_tf
    assert "111122223333" in backend and "111122223333" not in main_tf, "the account stays out of the infrastructure"
    assert list(cloud.buckets) == cloud.hardened and len(cloud.hardened) == 1


async def test_scn_027a_a_store_that_is_not_private_is_not_used(cloud, project):
    """REQ-027 SCN-027a"""
    cloud.refuse_hardening = True
    result = await generate(project)
    assert result["current_step"] == "generation_error" and "AccessDenied" in result["errors"][0]


async def test_scn_027a_an_unknown_account_stops(cloud, monkeypatch, project):
    """REQ-027 SCN-027a"""
    monkeypatch.setattr(state_backend, "account_id", lambda: None)
    assert (await generate(project))["current_step"] == "generation_error"


async def test_scn_027a_terraform_receives_the_store(monkeypatch, tmp_path):
    """REQ-027 SCN-027a"""
    ran = []

    async def capture(self, args, workdir, on_line=None):
        ran.append(args)
    monkeypatch.setattr(TerraformRunner, "_run_streaming_async", capture)
    await TerraformRunner().init_streaming(tmp_path)
    (tmp_path / "backend.hcl").write_text("")
    await TerraformRunner().init_streaming(tmp_path)
    assert ran == [["init", "-no-color"], ["init", "-no-color", "-reconfigure", "-backend-config=backend.hcl"]]


@pytest.mark.parametrize("command", ["apply", "destroy", "plan"])
def test_scn_027b_a_busy_environment_is_not_changed(command):
    """REQ-027 SCN-027b"""
    from aetherdeploy.agent.nodes.execution import _extract_tf_error
    told = _extract_tf_error("Error: Error acquiring the state lock\n\nLock Info:\n  ID: 1\n  Who: ana@laptop\n")
    assert "busy" in told and "ana@laptop" in told and "Nothing was changed" in told


async def test_scn_027c_a_previous_store_is_not_duplicated(cloud, project):
    """REQ-027 SCN-027c"""
    name = project.name.replace("_", "-")
    cloud.buckets[f"{name}-tfstate-prod"] = [f"{name}/prod/terraform.tfstate"]
    result = await generate(project)
    assert result["current_step"] == "generation_error"
    assert "aws s3 mv" in result["errors"][0] and f"{name}-tfstate-prod" in result["errors"][0]

    # Once moved, it goes on.
    del cloud.buckets[f"{name}-tfstate-prod"]
    assert (await generate(project))["current_step"] == "generation_done"


def test_scn_027c_the_conversation_applies_nothing(cloud, repo, talk, controls, aws_credentials):
    """REQ-027 SCN-027c"""
    name = repo.path.name.replace("_", "-")
    cloud.buckets[f"{name}-tfstate-feature"] = [f"{name}/feature/terraform.tfstate"]
    repo.branch("feature/total", "release/1.5.0")
    assert "aws s3 mv" in said(talk("deploy to feature", YES)) and controls == []


def test_scn_027a_the_generated_files_stay_out_of_git(repo, talk, controls, aws_credentials):
    """REQ-027 SCN-027a: pueden contener el estado."""
    repo.branch("feature/total", "release/1.5.0")
    talk("deploy to feature", YES)
    assert controls and repo("status", "--porcelain", "--untracked-files=all") == ""
