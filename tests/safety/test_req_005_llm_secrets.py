"""REQ-005 — Los secretos no llegan a la IA."""
from __future__ import annotations

import pytest

from aetherdeploy.analyzers.llm_enricher import _build_context

SECRET = "fake-secret-value"


@pytest.mark.parametrize("line", [
    f"DB_PASSWORD={SECRET}",
    f"export DB_PASSWORD='{SECRET}'",
    f"DB_PASSWORD: {SECRET}",
    f'DB_PASSWORD="first\n{SECRET}\nlast"',
    f"# old one: {SECRET}\nDB_PASSWORD=x",
])
def test_scn_005a_env_file_values(tmp_path, line):
    """REQ-005 SCN-005a"""
    (tmp_path / ".env").write_text(line + "\n")
    context = _build_context(tmp_path, [])
    assert "DB_PASSWORD" in context
    assert SECRET not in context


COMPOSE = f"""services:
  db:
    image: postgres:16
    ports:
      - "5432:5432"
    environment:
      POSTGRES_PASSWORD: {SECRET}
      - API_TOKEN={SECRET}
    command: ["run", "--password", "{SECRET}"]
    entrypoint: |
      login {SECRET}
    labels:
      - {SECRET}
"""


@pytest.mark.parametrize("name, content, kept", [
    ("docker-compose.yml", COMPOSE, ["POSTGRES_PASSWORD", "API_TOKEN", "postgres:16", "5432:5432"]),
    ("docker-compose.override.yml", COMPOSE, ["POSTGRES_PASSWORD"]),
    ("application.yml", f"spring:\n  datasource:\n    password: {SECRET}\n", ["datasource", "password"]),
    ("application.properties", f"spring.datasource.password={SECRET}\n", ["spring.datasource.password"]),
    ("Dockerfile", f"FROM node:20\nENV API_TOKEN={SECRET}\nARG KEY {SECRET}\nRUN login {SECRET}\n", ["node:20", "API_TOKEN"]),
    ("README.md", f"Set DB_PASSWORD={SECRET} or postgres://user:{SECRET}@host/db\n", ["DB_PASSWORD"]),
    ("requirements.txt", f"--index-url https://user:{SECRET}@pypi.example/simple\nfastapi==0.110\n", ["fastapi==0.110"]),
    ("package.json", f'{{"config": {{"token": "{SECRET}"}}}}', []),
])
def test_scn_005b_configuration_values(tmp_path, name, content, kept):
    """REQ-005 SCN-005b"""
    (tmp_path / name).write_text(content)
    context = _build_context(tmp_path, [])
    assert SECRET not in context
    for text in kept:
        assert text in context
