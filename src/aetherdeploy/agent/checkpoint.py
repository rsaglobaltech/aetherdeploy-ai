"""SQLite checkpoints that work from both sync and async graph calls.

LangGraph's ``SqliteSaver`` refuses the async methods that ``astream`` needs,
and its ``AsyncSqliteSaver`` refuses the sync ones that ``get_state`` and
``update_state`` need inside a running loop. The agent uses both. The database
is a small local file, so the async methods call the sync ones.
"""
from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver


class AsyncCapableSqliteSaver(SqliteSaver):
    async def aget_tuple(self, config):
        return self.get_tuple(config)

    async def alist(self, config, *, filter=None, before=None, limit=None) -> AsyncIterator:
        for item in self.list(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(self, config, checkpoint, metadata, new_versions):
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str = "") -> None:
        self.put_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        self.delete_thread(thread_id)
