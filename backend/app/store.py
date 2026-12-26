"""SQLite storage. Only extracted data is saved, never the uploaded files.
Move to PostgreSQL later by keeping the same four methods."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from threading import RLock
from uuid import uuid4

from app.contracts import Application

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "n7.db"


class ApplicationStore:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self.lock = RLock()  # hold it around read-modify-save
        self._run("CREATE TABLE IF NOT EXISTS applications (id TEXT PRIMARY KEY, data TEXT)")

    def _run(self, sql: str, parameters: tuple = ()) -> list:
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("PRAGMA secure_delete = ON")
            return connection.execute(sql, parameters).fetchall()

    def create(self, procedure_id: str) -> Application:
        application = Application(id=uuid4().hex, procedure_id=procedure_id)
        self.save(application)
        return application

    def save(self, application: Application) -> None:
        self._run(
            "INSERT OR REPLACE INTO applications VALUES (?, ?)",
            (application.id, application.model_dump_json()),
        )

    def get(self, application_id: str) -> Application | None:
        rows = self._run("SELECT data FROM applications WHERE id = ?", (application_id,))
        return Application.model_validate_json(rows[0][0]) if rows else None

    def list(self) -> list[Application]:
        rows = self._run("SELECT data FROM applications ORDER BY id")
        return [Application.model_validate_json(row[0]) for row in rows]

    def delete(self, application_id: str) -> None:
        self._run("DELETE FROM applications WHERE id = ?", (application_id,))


store = ApplicationStore(os.getenv("N7_DB", DEFAULT_PATH))
