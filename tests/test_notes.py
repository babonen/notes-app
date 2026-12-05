"""Tests for the JSON API and the HTML UI."""

import time
from pathlib import Path

from fastapi.testclient import TestClient


def create(client: TestClient, title: str = "First", content: str = "Hello") -> dict:
    """Helper: create a note through the API and return its JSON."""
    response = client.post("/api/notes", json={"title": title, "content": content})
    assert response.status_code == 201
    return response.json()


# --- Health ---------------------------------------------------------------


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# --- Create / list / get --------------------------------------------------


def test_create_note(client: TestClient) -> None:
    response = client.post("/api/notes", json={"title": "Shopping", "content": "Milk"})
    assert response.status_code == 201
    note = response.json()
    assert isinstance(note["id"], int)
    assert note["title"] == "Shopping"
    assert note["content"] == "Milk"
    assert note["created_at"]
    assert note["created_at"] == note["updated_at"]


def test_create_note_content_defaults_to_empty(client: TestClient) -> None:
    response = client.post("/api/notes", json={"title": "Only title"})
    assert response.status_code == 201
    assert response.json()["content"] == ""


def test_list_notes_newest_first(client: TestClient) -> None:
    assert client.get("/api/notes").json() == []
    first = create(client, "First")
    second = create(client, "Second")

    notes = client.get("/api/notes").json()
    assert [n["id"] for n in notes] == [second["id"], first["id"]]


def test_get_note(client: TestClient) -> None:
    created = create(client)
    response = client.get(f"/api/notes/{created['id']}")
    assert response.status_code == 200
    assert response.json() == created


def test_get_unknown_note_returns_404(client: TestClient) -> None:
    response = client.get("/api/notes/9999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Note not found"}


# --- Update ---------------------------------------------------------------


def test_update_note(client: TestClient) -> None:
    created = create(client, "Old title", "Old content")
    time.sleep(0.05)  # make sure the clock moves on, so updated_at differs

    response = client.put(
        f"/api/notes/{created['id']}", json={"title": "New title", "content": "New content"}
    )
    assert response.status_code == 200
    updated = response.json()
    assert updated["title"] == "New title"
    assert updated["content"] == "New content"
    assert updated["created_at"] == created["created_at"]
    assert updated["updated_at"] > created["updated_at"]

    # The change is really stored, not only returned.
    assert client.get(f"/api/notes/{created['id']}").json() == updated


def test_update_unknown_note_returns_404(client: TestClient) -> None:
    response = client.put("/api/notes/9999", json={"title": "x", "content": ""})
    assert response.status_code == 404


# --- Delete ---------------------------------------------------------------


def test_delete_note(client: TestClient) -> None:
    created = create(client)
    response = client.delete(f"/api/notes/{created['id']}")
    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/api/notes/{created['id']}").status_code == 404


def test_delete_unknown_note_returns_404(client: TestClient) -> None:
    assert client.delete("/api/notes/9999").status_code == 404


# --- Validation -----------------------------------------------------------


def test_empty_title_returns_422(client: TestClient) -> None:
    response = client.post("/api/notes", json={"title": "", "content": "x"})
    assert response.status_code == 422


def test_too_long_title_returns_422(client: TestClient) -> None:
    response = client.post("/api/notes", json={"title": "a" * 201})
    assert response.status_code == 422


def test_too_long_content_returns_422(client: TestClient) -> None:
    response = client.post("/api/notes", json={"title": "ok", "content": "a" * 5001})
    assert response.status_code == 422


def test_update_with_empty_title_returns_422(client: TestClient) -> None:
    created = create(client)
    response = client.put(f"/api/notes/{created['id']}", json={"title": "", "content": ""})
    assert response.status_code == 422


# --- Web UI ---------------------------------------------------------------


def test_index_shows_notes(client: TestClient) -> None:
    create(client, "Visible on the page")
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Visible on the page" in response.text


def test_index_without_notes(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "No notes yet." in response.text


def test_form_create_redirects(client: TestClient) -> None:
    # follow_redirects=False lets us check the 303 itself instead of the page after it.
    response = client.post(
        "/notes", data={"title": "From form", "content": "Body"}, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/"

    notes = client.get("/api/notes").json()
    assert len(notes) == 1
    assert notes[0]["title"] == "From form"
    assert notes[0]["content"] == "Body"


def test_form_create_with_empty_title_returns_422(client: TestClient) -> None:
    response = client.post("/notes", data={"title": "", "content": "x"}, follow_redirects=False)
    assert response.status_code == 422
    assert client.get("/api/notes").json() == []


def test_form_delete_removes_note(client: TestClient) -> None:
    created = create(client, "Delete me")
    response = client.post(f"/notes/{created['id']}/delete", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert client.get(f"/api/notes/{created['id']}").status_code == 404
    assert "Delete me" not in client.get("/").text


def test_html_is_escaped(client: TestClient) -> None:
    create(client, "<script>alert(1)</script>")
    page = client.get("/").text
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


# --- Test isolation -------------------------------------------------------


def test_uses_temporary_database(client: TestClient, db_path: Path) -> None:
    create(client)
    assert db_path.exists()
    assert db_path.name == "test.db"
