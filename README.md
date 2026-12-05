# notes-app

A small notes web app for learning: **FastAPI**, **Jinja2** templates and **SQLite** (Python's built-in `sqlite3`, no ORM).
It has a simple HTML page to add and delete notes and a JSON API. It is tested with **ruff** and **pytest** in GitHub Actions
and deployed to **Azure App Service** (Linux, Python 3.14).

## Project structure

```
main.py                  FastAPI app (`app`), all routes
app/db.py                SQLite code (create table, CRUD functions)
app/models.py            Pydantic models (input validation, response shape)
app/templates/index.html The web page
tests/                   pytest tests (use a temporary database)
ruff.toml / pytest.ini   Tool settings
```

## Setup (Windows PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

On Linux/macOS use `python3 -m venv .venv` and `source .venv/bin/activate`.

`requirements.txt` holds what the app needs at runtime (Azure installs this).
`requirements-dev.txt` adds the test and lint tools.

## Run the app

```powershell
uvicorn main:app --reload
```

- Web page: http://127.0.0.1:8000
- Interactive API docs: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/health

The database file is `notes.db` in the current folder. Set the environment variable
`NOTES_DB_PATH` to use another location (on Azure: `/home/data/notes.db`, because `/home` is persistent storage).

## API

| Method | Path              | Result                                |
|--------|-------------------|---------------------------------------|
| GET    | `/health`         | `{"status": "ok"}`                    |
| GET    | `/api/notes`      | All notes, newest first               |
| POST   | `/api/notes`      | Create a note → 201                   |
| GET    | `/api/notes/{id}` | One note, 404 if not found            |
| PUT    | `/api/notes/{id}` | Update title + content, 404 if missing |
| DELETE | `/api/notes/{id}` | 204, 404 if not found                 |

Invalid input (e.g. an empty title, or a title longer than 200 characters) returns 422.

## Lint and test

```powershell
ruff check .      # find problems
ruff format .     # format the code
pytest -v         # run the tests
```

The tests point `NOTES_DB_PATH` to a temporary file, so they never touch your `notes.db`.
