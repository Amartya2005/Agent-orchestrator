"""SQLite checkpoint lifecycle for the local CLI."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


@contextmanager
def open_checkpointer(database_path: Path) -> Iterator[object]:
    """Open a local SQLite checkpointer and close it reliably.

    The database is a private local artifact. Do not share it with untrusted users.
    """
    from langgraph.checkpoint.sqlite import SqliteSaver

    database_path = database_path.expanduser().resolve()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with SqliteSaver.from_conn_string(str(database_path)) as saver:
        saver.setup()
        yield saver
