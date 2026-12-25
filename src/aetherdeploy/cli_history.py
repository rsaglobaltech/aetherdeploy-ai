"""Inspect and resume persisted agent sessions (MEJORAS.md §1.2).

Reads the SQLite checkpoint database produced by
:func:`aetherdeploy.agent.graph.make_sqlite_checkpointer` and exposes the list
of past threads with their last known state.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .agent.graph import default_checkpoint_path, make_sqlite_checkpointer


@dataclass
class ThreadRecord:
    thread_id: str
    last_step: str
    last_checkpoint_ts: str
    project_path: str | None
    requested_action: str | None


def _open(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise FileNotFoundError(
            f"No checkpoint database at {path}. Run a deploy with --persist first."
        )
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def list_threads(db_path: Path | str | None = None, limit: int = 50) -> list[ThreadRecord]:
    """List the most recent threads in the checkpoint DB.

    Returns the latest checkpoint per ``thread_id`` ordered by recency. Empty
    list if the table exists but holds no rows.
    """
    path = Path(db_path) if db_path else default_checkpoint_path()
    conn = _open(path)
    try:
        # Discover the checkpoints table — SqliteSaver creates "checkpoints".
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='checkpoints'"
        ).fetchall()
        if not rows:
            return []
        threads = conn.execute(
            """
            SELECT thread_id, MAX(checkpoint_id) AS latest
            FROM checkpoints GROUP BY thread_id ORDER BY latest DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()

    saver = make_sqlite_checkpointer(path)
    try:
        return [_summary(saver, row["thread_id"]) for row in threads]
    finally:
        saver.conn.close()


def _summary(saver, thread_id: str) -> ThreadRecord:
    """Reads the last checkpoint with the serializer that wrote it."""
    try:
        saved = saver.get_tuple({"configurable": {"thread_id": thread_id}})
        checkpoint = saved.checkpoint if saved else {}
    except Exception:  # noqa: BLE001 — one unreadable session must not hide the others
        checkpoint = {}
    values = checkpoint.get("channel_values", {})
    return ThreadRecord(
        thread_id=thread_id,
        last_step=str(values.get("current_step") or "unknown"),
        last_checkpoint_ts=str(checkpoint.get("ts") or ""),
        project_path=values.get("project_path"),
        requested_action=values.get("requested_action"),
    )
