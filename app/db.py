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
        # One row per (note, tag). Old databases simply get this new table.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS note_tags (
                note_id INTEGER NOT NULL,
                tag     TEXT NOT NULL,
                PRIMARY KEY (note_id, tag)
            )
            """
        )


def _with_tags(conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    """Convert note rows to dicts and add a sorted `tags` list to each."""
    notes = [dict(row) for row in rows]
    tags: dict[int, list[str]] = {}
    for r in conn.execute("SELECT note_id, tag FROM note_tags ORDER BY tag"):
        tags.setdefault(r["note_id"], []).append(r["tag"])
    for note in notes:
        note["tags"] = tags.get(note["id"], [])
    return notes


def _set_tags(conn: sqlite3.Connection, note_id: int, tags: list[str]) -> None:
    conn.execute("DELETE FROM note_tags WHERE note_id = ?", (note_id,))
    conn.executemany(
        "INSERT INTO note_tags (note_id, tag) VALUES (?, ?)", [(note_id, t) for t in tags]
    )


def all_tags() -> list[dict[str, Any]]:
    """Return every tag in use with the number of notes that have it, A-Z."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT tag, COUNT(*) AS count FROM note_tags GROUP BY tag ORDER BY tag"
        ).fetchall()
    return [dict(row) for row in rows]


def _casefold(value: str | None) -> str:
    return (value or "").casefold()


def list_notes(search: str | None = None, tag: str | None = None) -> list[dict[str, Any]]:
    """Return notes, newest first.

    If `search` is given, only notes whose title or content contains it
    (case-insensitive) are returned. If `tag` is given, only notes with that
    tag are returned. Both filters can be combined.
    """
    # id DESC breaks ties if two notes share the same timestamp.
    order = " ORDER BY created_at DESC, id DESC"
    search = (search or "").strip()
    tag = (tag or "").strip().casefold()
    conditions: list[str] = []
    params: list[Any] = []
    if search:
        # SQLite's own lower()/LIKE only handle ASCII letters (Ä != ä), so we
        # register Python's str.casefold() as an SQL function for this connection.
        # instr() is a plain substring search, so % and _ in the search text
        # have no special meaning (unlike with LIKE).
        conditions.append("(instr(casefold(title), ?) > 0 OR instr(casefold(content), ?) > 0)")
        params += [search.casefold(), search.casefold()]
    if tag:
        conditions.append("id IN (SELECT note_id FROM note_tags WHERE tag = ?)")
        params.append(tag)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    with _connect() as conn:
        conn.create_function("casefold", 1, _casefold, deterministic=True)
        rows = conn.execute("SELECT * FROM notes" + where + order, params).fetchall()
        return _with_tags(conn, rows)


def recent_notes(limit: int = 3) -> list[dict[str, Any]]:
    """Return the `limit` most recently modified notes (created or edited), newest first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM notes ORDER BY updated_at DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()
        return _with_tags(conn, rows)


def get_note(note_id: int) -> dict[str, Any] | None:
    """Return one note, or None if it does not exist."""
    with _connect() as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return _with_tags(conn, [row])[0] if row else None


def create_note(title: str, content: str = "", tags: list[str] | None = None) -> dict[str, Any]:
    """Insert a new note and return it."""
    now = _now()
    with _connect() as conn:
        cursor = conn.execute(
            "INSERT INTO notes (title, content, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (title, content, now, now),
        )
        new_id = cursor.lastrowid
        assert new_id is not None
        _set_tags(conn, new_id, tags or [])
    return {
        "id": new_id,
        "title": title,
        "content": content,
        "tags": sorted(tags or []),
        "created_at": now,
        "updated_at": now,
    }


def update_note(
    note_id: int, title: str, content: str, tags: list[str] | None = None
) -> dict[str, Any] | None:
    """Change title, content and tags (None keeps them). Returns the note, or None if missing."""
    with _connect() as conn:
        cursor = conn.execute(
            "UPDATE notes SET title = ?, content = ?, updated_at = ? WHERE id = ?",
            (title, content, _now(), note_id),
        )
        if cursor.rowcount == 0:
            return None
        if tags is not None:
            _set_tags(conn, note_id, tags)
    return get_note(note_id)


def delete_note(note_id: int) -> bool:
    """Delete a note. Returns True if a row was deleted, False if not found."""
    with _connect() as conn:
        cursor = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        conn.execute("DELETE FROM note_tags WHERE note_id = ?", (note_id,))
        return cursor.rowcount > 0
