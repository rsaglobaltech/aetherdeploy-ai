"""Tests against the real AWS Emulator, Terraform and Docker.

They build an image and download providers, so they only run on request:
``AETHER_EMULATOR_TESTS=1 pytest tests/emulator``. CI runs them on every pull request.
"""
from __future__ import annotations

import os

import pytest


def pytest_collection_modifyitems(items):
    if os.environ.get("AETHER_EMULATOR_TESTS") == "1":
        return
    skip = pytest.mark.skip(reason="set AETHER_EMULATOR_TESTS=1 to run against AWS Emulator")
    for item in items:
        if "tests/emulator" in item.path.as_posix():
            item.add_marker(skip)
