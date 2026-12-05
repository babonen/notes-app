"""Pydantic models: they describe and validate the JSON going in and out of the API.

If a request body breaks these rules (e.g. empty title), FastAPI automatically
answers with 422 Unprocessable Entity before our code even runs.
"""

from pydantic import BaseModel, Field


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(default="", max_length=5000)


class NoteUpdate(NoteCreate):
    """Same fields and rules as NoteCreate (a PUT replaces title and content)."""


class Note(BaseModel):
    id: int
    title: str
    content: str
    created_at: str  # ISO 8601, UTC
    updated_at: str  # ISO 8601, UTC
