"""REQ-023 — Los registros se conservan."""
from __future__ import annotations

import re

import pytest

from .conftest import WITH_SERVER, block, generate


def retention(main_tf: str) -> str:
    return re.search(r"retention_in_days\s+= (\d+)", block(main_tf, 'resource "aws_cloudwatch_log_group" "app"')).group(1)


@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_023a_prod_keeps_them_30_days(profile):
    """REQ-023 SCN-023a"""
    main_tf = generate(profile)
    task = block(main_tf, 'resource "aws_ecs_task_definition" "app"')
    assert 'logDriver = "awslogs"' in task and "aws_cloudwatch_log_group.app.name" in task
    assert retention(main_tf) == "30"


@pytest.mark.parametrize("env", ["feature", "hotfix"])
@pytest.mark.parametrize("profile", WITH_SERVER)
def test_scn_023b_the_others_keep_them_7_days(profile, env):
    """REQ-023 SCN-023b"""
    assert retention(generate(profile, env)) == "7"
