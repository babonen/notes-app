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


# --- Tags -----------------------------------------------------------------


def create_tagged(client: TestClient, title: str, tags: list[str]) -> dict:
    response = client.post("/api/notes", json={"title": title, "tags": tags})
    assert response.status_code == 201
    return response.json()


def test_note_without_tags_has_empty_list(client: TestClient) -> None:
    assert create(client)["tags"] == []


def test_create_note_with_tags_normalizes(client: TestClient) -> None:
    note = create_tagged(client, "T", [" Work ", "IDEA", "work", ""])
    assert note["tags"] == ["work", "idea"]
    assert client.get(f"/api/notes/{note['id']}").json()["tags"] == ["idea", "work"]


def test_more_than_five_tags_rejected(client: TestClient) -> None:
    response = client.post("/api/notes", json={"title": "T", "tags": list("abcdef")})
    assert response.status_code == 422


def test_five_tags_allowed(client: TestClient) -> None:
    assert len(create_tagged(client, "T", list("abcde"))["tags"]) == 5


def test_too_long_tag_rejected(client: TestClient) -> None:
    response = client.post("/api/notes", json={"title": "T", "tags": ["x" * 31]})
    assert response.status_code == 422


def test_update_replaces_tags(client: TestClient) -> None:
    note = create_tagged(client, "T", ["a", "b"])
    response = client.put(f"/api/notes/{note['id']}", json={"title": "T", "tags": ["c"]})
    assert response.status_code == 200
    assert response.json()["tags"] == ["c"]


def test_filter_notes_by_tag(client: TestClient) -> None:
    create_tagged(client, "Work note", ["work"])
    create_tagged(client, "Home note", ["home"])
    titles = [n["title"] for n in client.get("/api/notes", params={"tag": "WORK"}).json()]
    assert titles == ["Work note"]


def test_filter_by_tag_and_search(client: TestClient) -> None:
    create_tagged(client, "Alpha", ["x"])
    create_tagged(client, "Beta", ["x"])
    notes = client.get("/api/notes", params={"tag": "x", "q": "alp"}).json()
    assert [n["title"] for n in notes] == ["Alpha"]


def test_list_tags_with_counts(client: TestClient) -> None:
    create_tagged(client, "1", ["a", "b"])
    create_tagged(client, "2", ["a"])
    assert client.get("/api/tags").json() == [
        {"tag": "a", "count": 2},
        {"tag": "b", "count": 1},
    ]


def test_delete_note_removes_its_tags(client: TestClient) -> None:
    note = create_tagged(client, "T", ["gone"])
    client.delete(f"/api/notes/{note['id']}")
    assert client.get("/api/tags").json() == []


def test_ui_create_note_with_tags(client: TestClient) -> None:
    response = client.post(
        "/notes",
        data={"title": "UI", "content": "", "tags": "Foo, bar"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert client.get("/api/notes").json()[0]["tags"] == ["bar", "foo"]


def test_ui_create_note_too_many_tags(client: TestClient) -> None:
    response = client.post("/notes", data={"title": "UI", "tags": "a,b,c,d,e,f"})
    assert response.status_code == 422


def test_ui_filter_by_tag(client: TestClient) -> None:
    create_tagged(client, "Work note", ["work"])
    create_tagged(client, "Home note", ["home"])
    page = client.get("/", params={"tag": "work"}).text
    assert "Filter by tags" in page
    assert "Work note" in page
    assert "Home note" not in page
