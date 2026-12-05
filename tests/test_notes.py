"""Tests for the JSON API and the HTML UI."""

import time
from pathlib import Path

from fastapi.testclient import TestClient
from httpx import Response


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


def test_index_has_footer(client: TestClient) -> None:
    page = client.get("/").text
    assert "<footer" in page
    assert "these note app is created by the holy babonen" in page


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


# --- Search ---------------------------------------------------------------


def titles(response: Response) -> list[str]:
    """Helper: titles from a /api/notes response, in order."""
    return [n["title"] for n in response.json()]


def test_api_search_matches_title_and_content(client: TestClient) -> None:
    create(client, "Shopping list", "Milk, bread")
    create(client, "Meeting", "Bring the milk for coffee")
    create(client, "Holidays", "Book train")

    response = client.get("/api/notes", params={"q": "milk"})
    assert response.status_code == 200
    # Both matches (one in content only), newest first; "Holidays" is filtered out.
    assert titles(response) == ["Meeting", "Shopping list"]


def test_api_search_is_case_insensitive_including_umlauts(client: TestClient) -> None:
    create(client, "Äpfel kaufen")
    create(client, "Straße", "GRÜN")
    assert titles(client.get("/api/notes", params={"q": "äpfel"})) == ["Äpfel kaufen"]
    assert titles(client.get("/api/notes", params={"q": "grün"})) == ["Straße"]
    # casefold() maps ß to "ss", so both spellings match.
    assert titles(client.get("/api/notes", params={"q": "STRASSE"})) == ["Straße"]


def test_api_search_no_match_returns_empty_list(client: TestClient) -> None:
    create(client, "Something")
    response = client.get("/api/notes", params={"q": "nothing-like-this"})
    assert response.status_code == 200
    assert response.json() == []


def test_api_search_empty_or_blank_query_returns_all(client: TestClient) -> None:
    create(client, "One")
    create(client, "Two")
    assert len(client.get("/api/notes", params={"q": ""}).json()) == 2
    assert len(client.get("/api/notes", params={"q": "   "}).json()) == 2


def test_api_search_treats_wildcards_literally(client: TestClient) -> None:
    # % and _ are wildcards in SQL LIKE; our search must treat them as normal text.
    create(client, "100% done")
    create(client, "Other note")
    assert titles(client.get("/api/notes", params={"q": "%"})) == ["100% done"]
    assert titles(client.get("/api/notes", params={"q": "_"})) == []


def test_api_search_too_long_query_returns_422(client: TestClient) -> None:
    response = client.get("/api/notes", params={"q": "a" * 201})
    assert response.status_code == 422


def test_ui_search_filters_notes(client: TestClient) -> None:
    create(client, "Visible match")
    create(client, "Hidden other")
    page = client.get("/", params={"q": "match"}).text
    assert "Visible match" in page
    assert "Hidden other" not in page
    assert "1 result for" in page
    assert 'value="match"' in page  # search box keeps the term
    assert 'href="/">Clear' in page


def test_ui_search_without_results(client: TestClient) -> None:
    create(client, "Something")
    page = client.get("/", params={"q": "zzz"}).text
    assert "No notes match your search." in page
    assert "No notes yet." not in page


def test_ui_search_term_is_escaped(client: TestClient) -> None:
    page = client.get("/", params={"q": '"><script>alert(1)</script>'}).text
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


# --- Recent notes ---------------------------------------------------------


def test_api_recent_notes_returns_three_last_modified(client: TestClient) -> None:
    first = create(client, "One")
    create(client, "Two")
    create(client, "Three")
    create(client, "Four")
    time.sleep(0.05)
    # Editing the oldest note makes it the most recently modified.
    client.put(f"/api/notes/{first['id']}", json={"title": "One edited", "content": ""})

    response = client.get("/api/notes-recent")
    assert response.status_code == 200
    assert titles(response) == ["One edited", "Four", "Three"]


def test_api_recent_notes_empty(client: TestClient) -> None:
    assert client.get("/api/notes-recent").json() == []


def test_ui_recent_view_shows_only_three(client: TestClient) -> None:
    for name in ("Alpha", "Bravo", "Charlie", "Delta"):
        create(client, name)
    page = client.get("/", params={"recent": "true"}).text
    assert "Delta" in page
    assert "Charlie" in page
    assert "Bravo" in page
    assert "Alpha" not in page
    assert "Show all notes" in page


def test_ui_has_recent_notes_button(client: TestClient) -> None:
    page = client.get("/").text
    assert 'href="/?recent=true"' in page


# --- Test isolation -------------------------------------------------------


def test_uses_temporary_database(client: TestClient, db_path: Path) -> None:
    create(client)
    assert db_path.exists()
    assert db_path.name == "test.db"
