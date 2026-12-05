"""Entry point. Azure App Service (and uvicorn) look for the object `app` in this file."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, Form, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app import db
from app.models import Note, NoteCreate, NoteUpdate, parse_tag_string

# Absolute path, so templates are found no matter which folder the app starts in.
TEMPLATES_DIR = Path(__file__).parent / "app" / "templates"
templates = Jinja2Templates(directory=TEMPLATES_DIR)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Code before `yield` runs once at startup, code after it at shutdown.
    db.init_db()
    yield


app = FastAPI(title="Notes App", lifespan=lifespan)

NOT_FOUND = "Note not found"


# --- Health check ---------------------------------------------------------


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# --- JSON API -------------------------------------------------------------


@app.get("/api/notes")
def api_list_notes(
    q: Annotated[str | None, Query(max_length=200)] = None,
    tag: Annotated[str | None, Query(max_length=30)] = None,
) -> list[Note]:
    """List all notes, optionally filtered by `?q=...` (title/content) and `?tag=...`."""
    return [Note(**n) for n in db.list_notes(q, tag)]


@app.get("/api/tags")
def api_list_tags() -> list[dict[str, Any]]:
    """All tags in use with the number of notes using each."""
    return db.all_tags()


@app.post("/api/notes", status_code=status.HTTP_201_CREATED)
def api_create_note(payload: NoteCreate) -> Note:
    return Note(**db.create_note(payload.title, payload.content, payload.tags))


@app.get("/api/notes/{note_id}")
def api_get_note(note_id: int) -> Note:
    note = db.get_note(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return Note(**note)


@app.put("/api/notes/{note_id}")
def api_update_note(note_id: int, payload: NoteUpdate) -> Note:
    note = db.update_note(note_id, payload.title, payload.content, payload.tags)
    if note is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return Note(**note)


@app.delete("/api/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def api_delete_note(note_id: int) -> Response:
    if not db.delete_note(note_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    # 204 means "success, no body", so we return an empty response.
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Web UI ---------------------------------------------------------------
# HTML forms can only send GET and POST, so the UI has its own POST routes.
# After a POST we redirect (303 See Other) back to "/", so a browser refresh
# does not submit the form a second time ("Post/Redirect/Get" pattern).


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    q: Annotated[str | None, Query(max_length=200)] = None,
    tag: Annotated[str | None, Query(max_length=30)] = None,
    recent: bool = False,
) -> HTMLResponse:
    # The search box is a GET form, so the search term ends up in the URL (/?q=...)
    # and a search result can be bookmarked or shared.
    # /?recent=true shows only the three most recently modified notes.
    # /?tag=work shows only notes with that tag (combinable with q).
    q = (q or "").strip()
    tag = (tag or "").strip().casefold()
    if recent:
        q = tag = ""
        notes = db.recent_notes()
    else:
        notes = db.list_notes(q, tag)
    context = {"notes": notes, "q": q, "tag": tag, "recent": recent, "all_tags": db.all_tags()}
    return templates.TemplateResponse(request, "index.html", context)


@app.get("/api/notes-recent")
def api_recent_notes() -> list[Note]:
    """The three most recently modified notes, newest first."""
    return [Note(**n) for n in db.recent_notes()]


@app.post("/notes")
def ui_create_note(
    title: Annotated[str, Form(min_length=1, max_length=200)],
    content: Annotated[str, Form(max_length=5000)] = "",
    tags: Annotated[str, Form(max_length=300)] = "",  # comma-separated, e.g. "work, idea"
) -> RedirectResponse:
    try:
        tag_list = parse_tag_string(tags)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    db.create_note(title, content, tag_list)
    return RedirectResponse("/", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/notes/{note_id}/delete")
def ui_delete_note(note_id: int) -> RedirectResponse:
    # Deleting an already-deleted note (e.g. double click) just goes back to the list.
    db.delete_note(note_id)
    return RedirectResponse("/", status_code=status.HTTP_303_SEE_OTHER)
