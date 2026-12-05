"""All SQLite access for the notes app.

Every function opens its own short-lived connection. That keeps things simple
and safe: SQLite connections should not be shared between threads, and FastAPI
may run requests in different threads.
"""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = "notes.db"


def _db_path() -> Path:
    # Read the variable on every call (not at import time), so tests can
    # point it to a temporary file with monkeypatch.setenv().
    return Path(os.environ.get("NOTES_DB_PATH", DEFAULT_DB_PATH))


def _now() -> str:
    # Fixed format with microseconds, so the strings always sort correctly.
    return datetime.now(UTC).isoformat(timespec="microseconds")


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """Open a connection, commit on success, roll back on error, always close."""
    path = _db_path()
    # In Azure the path is /home/data/notes.db and /home/data may not exist yet.
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row  # rows behave like dicts: row["title"]
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Create the notes table if it does not exist yet."""
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                title      TEXT NOT NULL,
                content    TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


def _casefold(value: str | None) -> str:
    return (value or "").casefold()


def list_notes(search: str | None = None) -> list[dict[str, Any]]:
    """Return notes, newest first.

    If `search` is given, only notes whose title or content contains it
    (case-insensitive) are returned.
    """
    # id DESC breaks ties if two notes share the same timestamp.
    order = " ORDER BY created_at DESC, id DESC"
    search = (search or "").strip()
    with _connect() as conn:
        if not search:
            rows = conn.execute("SELECT * FROM notes" + order).fetchall()
        else:
            # SQLite's own lower()/LIKE only handle ASCII letters (Ä != ä), so we
            # register Python's str.casefold() as an SQL function for this connection.
            # instr() is a plain substring search, so % and _ in the search text
            # have no special meaning (unlike with LIKE).
            conn.create_function("casefold", 1, _casefold, deterministic=True)
            rows = conn.execute(
                "SELECT * FROM notes"
                " WHERE instr(casefold(title), ?) > 0 OR instr(casefold(content), ?) > 0" + order,
                (search.casefold(), search.casefold()),
            ).fetchall()
    return [dict(row) for row in rows]


def recent_notes(limit: int = 3) -> list[dict[str, Any]]:
    """Return the `limit` most recently modified notes (created or edited), newest first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM notes ORDER BY updated_at DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]


def get_note(note_id: int) -> dict[str, Any] | None:
    """Return one note, or None if it does not exist."""
    with _connect() as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    return dict(row) if row else None


def create_note(title: str, content: str = "") -> dict[str, Any]:
    """Insert a new note and return it."""
    now = _now()
    with _connect() as conn:
        cursor = conn.execute(
            "INSERT INTO notes (title, content, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (title, content, now, now),
        )
        new_id = cursor.lastrowid
    return {
        "id": new_id,
        "title": title,
        "content": content,
        "created_at": now,
        "updated_at": now,
    }


def update_note(note_id: int, title: str, content: str) -> dict[str, Any] | None:
    """Change title and content. Returns the updated note, or None if not found."""
    with _connect() as conn:
        cursor = conn.execute(
            "UPDATE notes SET title = ?, content = ?, updated_at = ? WHERE id = ?",
            (title, content, _now(), note_id),
        )
        if cursor.rowcount == 0:
            return None
    return get_note(note_id)


def delete_note(note_id: int) -> bool:
    """Delete a note. Returns True if a row was deleted, False if not found."""
    with _connect() as conn:
        cursor = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        return cursor.rowcount > 0
