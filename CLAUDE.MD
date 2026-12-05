# Notes App – rules for Claude
- Python 3.14, FastAPI, SQLite (stdlib sqlite3), Jinja2 templates.
- App object lives in main.py as `app` (App Service expects main:app).
- Every new endpoint gets a pytest test in tests/ using FastAPI TestClient.
- Tests must use a temporary database (NOTES_DB_PATH via tmp_path), never notes.db.
- Run `ruff check .` and `pytest` before proposing a change as done.
- Keep it simple: no extra frameworks without asking.
- Never commit secrets, .env files or the database file.
- Explain changes briefly – this is a learning project.