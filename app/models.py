"""Pydantic models: they describe and validate the JSON going in and out of the API.

If a request body breaks these rules (e.g. empty title), FastAPI automatically
answers with 422 Unprocessable Entity before our code even runs.
"""

from pydantic import BaseModel, Field, field_validator

MAX_TAGS = 5
MAX_TAG_LENGTH = 30


def normalize_tags(tags: list[str]) -> list[str]:
    """Trim, lowercase and de-duplicate tags; raise ValueError if the rules are broken."""
    result: list[str] = []
    for tag in tags:
        tag = tag.strip().casefold()
        if tag and tag not in result:
            result.append(tag)
    if len(result) > MAX_TAGS:
        raise ValueError(f"a note can have at most {MAX_TAGS} tags")
    if any(len(tag) > MAX_TAG_LENGTH for tag in result):
        raise ValueError(f"a tag can have at most {MAX_TAG_LENGTH} characters")
    return result


def parse_tag_string(text: str) -> list[str]:
    """Turn the web form's comma-separated tag input ("a, b") into a normalized list."""
    return normalize_tags(text.split(","))


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(default="", max_length=5000)
    tags: list[str] = Field(default_factory=list)

    @field_validator("tags")
    @classmethod
    def _check_tags(cls, tags: list[str]) -> list[str]:
        return normalize_tags(tags)


class NoteUpdate(NoteCreate):
    """Same fields and rules as NoteCreate (a PUT replaces title and content)."""


class Note(BaseModel):
    id: int
    title: str
    content: str
    tags: list[str] = []
    created_at: str  # ISO 8601, UTC
    updated_at: str  # ISO 8601, UTC
