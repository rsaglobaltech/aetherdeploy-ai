"""REQ-033 — Ningún arreglo se pierde."""
from __future__ import annotations

import pytest

from safety.conftest import said

from .conftest import publish_first

YES = {"type": "confirm", "value": True}


@pytest.fixture
def live(repo, talk, cloud):
    """v1.4.0 in prod and release/1.5.0 open, with work of its own."""
    repo("tag", "-d", "v1.4.0")
    publish_first(repo, talk)
    repo("branch", "-D", "release/1.5.0")
    repo.branch("release/1.5.0", "main")
    repo.commit("new-work")
    repo("switch", "-q", "main")
    assert "prod" in cloud.applied
    return repo


def fix(live, talk) -> str:
    """Publishes hotfix/1.4.1 and returns what the person was told."""
    live.branch("hotfix/1.4.1", "main")
    live.commit("fix")
    assert "v1.4.1 is validated" in said(talk("deploy to hotfix", YES, YES))
    live.merge("hotfix/1.4.1", "main")
    live("tag", "v1.4.1")
    return said(talk("deploy to prod", YES, YES))


def test_scn_033a_a_hotfix_from_main(live, talk, cloud):
    """REQ-033 SCN-033a"""
    live.branch("hotfix/1.4.1", "main")
    live.commit("fix")
    talk("deploy to hotfix", YES, YES)
    assert "hotfix" in cloud.applied


def test_scn_033a_validated_again_after_merging_main(live, talk, cloud):
    """REQ-033 SCN-033a: lo que el propio sistema pide hacer no se rechaza."""
    live.branch("hotfix/1.4.1", "main")
    live.commit("fix")
    live.merge("hotfix/1.4.1", "main")
    live.merge("main", "release/1.5.0")
    live("switch", "-q", "hotfix/1.4.1")
    live("merge", "-q", "main")
    assert "v1.4.1 is validated" in said(talk("deploy to hotfix", YES, YES))


def test_scn_033b_a_hotfix_from_a_release(live, talk, cloud):
    """REQ-033 SCN-033b"""
    live.branch("hotfix/1.4.1", "release/1.5.0")
    told = said(talk("deploy to hotfix", YES, YES))
    assert "must start from v1.4.0" in told and "release/1.5.0" in told
    assert "hotfix" not in cloud.applied


def test_scn_033b_a_hotfix_without_what_is_in_prod(live, talk, cloud):
    """REQ-033 SCN-033b"""
    first = live("rev-list", "--max-parents=0", "main")
    live.commit("later")
    fixed = fix(live, talk)
    assert "v1.4.1 is in prod" in fixed
    live.branch("hotfix/1.4.2", first)
    assert "must start from v1.4.1" in said(talk("deploy to hotfix", YES, YES))


def test_scn_033c_open_releases_are_told(live, talk, cloud):
    """REQ-033 SCN-033c"""
    told = fix(live, talk)
    assert "merge main into release/1.5.0" in told and "release/1.4.0" not in told


def test_scn_033d_a_release_without_the_fix(live, talk, cloud):
    """REQ-033 SCN-033d"""
    fix(live, talk)
    live("switch", "-q", "release/1.5.0")
    told = said(talk("deploy to release", YES, YES))
    assert "lacks v1.4.1" in told and cloud.applied["release"] == cloud.builds[0]

    live("merge", "-q", "--no-edit", "main")
    assert "v1.5.0 is validated" in said(talk("deploy to release", YES, YES))


def test_scn_033d_a_version_without_the_fix_is_not_published(live, talk, cloud):
    """REQ-033 SCN-033d"""
    live("switch", "-q", "release/1.5.0")
    talk("deploy to release", YES, YES)
    before = live("rev-parse", "release/1.5.0")
    fix(live, talk)
    live("switch", "-q", "main")
    live("merge", "-q", "-s", "ours", "-m", "history only", "release/1.5.0")
    live("tag", "v1.5.0", before)
    live("switch", "-q", "--detach", "v1.5.0")
    assert "does not contain v1.4.1" in said(talk("deploy to prod", YES, YES))
