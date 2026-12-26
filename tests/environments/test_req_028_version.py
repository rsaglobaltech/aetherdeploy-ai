"""REQ-028 — A prod llega la versión validada."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import aetherdeploy.agent.nodes.execution as execution_mod
import aetherdeploy.providers.aws.site as site_mod
from aetherdeploy.providers.aws.releases import AlreadyExistsError, S3Store, releases_of
from cloud.conftest import site  # noqa: F401 — fixture
from safety.conftest import of_type, said

from .conftest import Repo

YES = {"type": "confirm", "value": True}


@pytest.fixture
def validated(repo, talk, cloud):
    """release/1.6.0 validated in release and merged into main."""
    repo.branch("release/1.6.0", "main")
    repo.commit("total")
    assert "v1.6.0 is validated" in said(talk("deploy to release", YES, YES))
    repo.merge("release/1.6.0", "main")
    return repo


def prod(talk) -> str:
    return said(talk("deploy to prod", YES, YES))


def test_scn_028a_the_same_image(validated, talk, cloud):
    """REQ-028 SCN-028a"""
    validated("tag", "v1.6.0")
    told = prod(talk)
    assert "v1.6.0 is in prod" in told and "destroy --env release" in told
    assert len(cloud.builds) == 1
    assert cloud.applied == {"release": cloud.builds[0], "prod": cloud.builds[0]}


def test_scn_028a_promoting_from_the_branch(validated, talk, cloud):
    """REQ-028 SCN-028a: el tag está en el merge, no en la rama."""
    validated("tag", "v1.6.0")
    validated("switch", "-q", "release/1.6.0")
    validated("merge", "-q", "--ff-only", "main")
    events = talk("deploy to release", YES, YES, {"type": "promote", "value": True}, YES)
    assert of_type(events, "waiting_promotion") and "v1.6.0 is in prod" in said(events)
    assert cloud.applied["prod"] == cloud.applied["release"]


def test_scn_028a_promoting_before_the_tag(repo, talk, cloud):
    """REQ-028 SCN-028a"""
    repo.branch("release/1.6.0", "main")
    events = talk("deploy to release", YES, YES, {"type": "promote", "value": True}, YES)
    assert "create the tag v1.6.0" in said(events) and "prod" not in cloud.applied


def test_scn_028b_main_has_something_else(validated, talk, cloud):
    """REQ-028 SCN-028b"""
    validated.commit("surprise")
    validated("tag", "v1.6.0")
    told = prod(talk)
    assert "surprise.txt" in told and "total.txt" not in told
    assert "prod" not in cloud.applied


def test_scn_028c_a_later_change_invalidates(validated, talk, cloud):
    """REQ-028 SCN-028c"""
    validated("switch", "-q", "release/1.6.0")
    validated.commit("late-fix")
    validated.merge("release/1.6.0", "main")
    validated("tag", "v1.6.0")
    told = prod(talk)
    assert "validate release/1.6.0 again" in told and "prod" not in cloud.applied


def test_scn_028d_the_tag_is_not_the_branch(validated, talk, cloud):
    """REQ-028 SCN-028d"""
    validated("tag", "v1.7.0")
    told = prod(talk)
    assert "v1.6.0" in told and "prod" not in cloud.applied


def test_scn_028e_a_moved_tag(validated, talk, cloud):
    """REQ-028 SCN-028e"""
    validated("tag", "v1.6.0")
    prod(talk)
    validated("commit", "-q", "--allow-empty", "-m", "same code")
    validated("tag", "-f", "v1.6.0")
    applies = cloud.controls.count("terraform apply:prod")
    told = prod(talk)
    assert "create a new one" in told and cloud.controls.count("terraform apply:prod") == applies


def test_scn_028b_a_tag_outside_main(repo, talk, cloud):
    """REQ-028 SCN-028b"""
    repo.branch("release/1.6.0", "main")
    repo.commit("total")
    talk("deploy to release", YES, YES)
    repo("tag", "v1.6.0")
    repo("switch", "-q", "--detach")
    assert "not in main" in prod(talk) and "prod" not in cloud.applied


def test_scn_028b_uncommitted_changes(validated, talk, cloud):
    """REQ-028 SCN-028b"""
    validated("tag", "v1.6.0")
    (validated.path / "total.txt").write_text("changed", encoding="utf-8")
    assert "total.txt" in prod(talk) and "prod" not in cloud.applied


def test_scn_028b_a_version_never_validated(repo, talk, cloud):
    """REQ-028 SCN-028b"""
    assert "never validated" in prod(talk) and cloud.applied == {}


def test_scn_028a_a_failed_release_validates_nothing(repo, talk, cloud, terraform):
    """REQ-028 SCN-028a"""
    terraform.fail_apply = True
    repo.branch("release/1.6.0", "main")
    assert "is validated" not in said(talk("deploy to release", YES, YES))
    assert releases_of(repo.path).validated("1.6.0") is None


def test_scn_028a_an_older_image_is_not_validated(repo, talk, cloud, monkeypatch):
    """REQ-028 SCN-028a"""
    monkeypatch.setenv("AETHER_BUILD_DISABLED", "1")
    repo.branch("release/1.6.0", "main")
    assert "AETHER_BUILD_DISABLED" in said(talk("deploy to release", YES, YES)) and cloud.applied == {}


def test_scn_028a_going_back_to_a_published_version(validated, talk, cloud):
    """REQ-028 SCN-028a"""
    validated("tag", "v1.6.0")
    prod(talk)
    validated.branch("release/1.7.0", "main")
    validated.commit("more")
    talk("deploy to release", YES, YES)
    validated.merge("release/1.7.0", "main")
    validated("tag", "v1.7.0")
    prod(talk)
    assert cloud.applied["prod"] == cloud.builds[1]
    validated("switch", "-q", "--detach", "v1.6.0")
    told = prod(talk)
    assert "v1.6.0 is in prod" in told and "destroy --env" not in told
    assert cloud.applied["prod"] == cloud.builds[0]


def test_scn_028f_the_same_files(site, talk, controls, terraform, aws_credentials, monkeypatch):  # noqa: F811
    """REQ-028 SCN-028f"""
    uploaded: dict[str, dict[str, bytes]] = {}

    class Aws:
        def upload_file(self, path, bucket, key, ExtraArgs=None):
            with open(path, "rb") as file:
                uploaded.setdefault(bucket, {})[key] = file.read()

        def create_invalidation(self, **_):
            pass

    async def healthy(endpoints, **_):
        return SimpleNamespace(ok=True, any_probed=False, checks=[], summary=lambda: "")

    monkeypatch.setattr(site_mod, "_client", lambda name, region: Aws())
    monkeypatch.setattr(execution_mod, "check_endpoints", healthy)
    (site / ".gitignore").write_text("dist/\n.aetherdeploy/\n", encoding="utf-8")
    repo = Repo(site)
    repo.branch("release/1.6.0", "main")
    terraform.outputs = {"s3_bucket": {"value": "release"}, "distribution_id": {"value": "E1"}}
    talk("deploy to release", YES, YES, path=site)
    repo.merge("release/1.6.0", "main")
    repo("tag", "-d", "v1.4.0")
    repo("tag", "v1.6.0")

    (site / "dist" / "index.html").write_text("compiled again", encoding="utf-8")
    terraform.outputs = {"s3_bucket": {"value": "prod"}, "distribution_id": {"value": "E2"}}
    talk("deploy to prod", YES, YES, path=site)
    assert uploaded["prod"] == uploaded["release"] and uploaded["prod"]["index.html"] == b"<h1>built</h1>"


class AwsError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


def test_scn_028e_the_record_is_written_once_and_errors_are_not_absence():
    """REQ-028 SCN-028e"""
    calls = []

    class S3:
        code = "PreconditionFailed"

        def put_object(self, **kwargs):
            calls.append(kwargs)
            raise AwsError(self.code)

        def get_object(self, **_):
            raise AwsError(self.code)

    client = S3()
    store = S3Store("b", "us-east-1", "1" * 12, client)
    with pytest.raises(AlreadyExistsError):
        store.write("k", b"", once=True)
    assert calls[0]["IfNoneMatch"] == "*" and calls[0]["ExpectedBucketOwner"] == "1" * 12
    client.code = "NoSuchKey"
    assert store.read("k") is None
    client.code = "AccessDenied"
    with pytest.raises(AwsError):
        store.read("k")
