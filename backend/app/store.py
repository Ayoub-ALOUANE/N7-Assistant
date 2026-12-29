"""SQLite storage. Only extracted data is saved, never the uploaded files.
Move to PostgreSQL later by keeping the same four methods."""
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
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
        self._run(
            "CREATE TABLE IF NOT EXISTS document_files "
            "(document_id TEXT PRIMARY KEY, application_id TEXT, filename TEXT, media_type TEXT, content BLOB)"
        )

    def _run(self, sql: str, parameters: tuple = ()) -> list:
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("PRAGMA secure_delete = ON")
            return connection.execute(sql, parameters).fetchall()

    def create(self, procedure_id: str, owner: str | None = None) -> Application:
        now = datetime.now(timezone.utc)
        application = Application(id=uuid4().hex, procedure_id=procedure_id, owner=owner,
                                  created_at=now, updated_at=now)
        self.save(application, touch=False)
        return application

    def save(self, application: Application, *, touch: bool = True) -> None:
        if touch:
            application.updated_at = datetime.now(timezone.utc)
        self._run(
            "INSERT OR REPLACE INTO applications VALUES (?, ?)",
            (application.id, application.model_dump_json()),
        )

    def get(self, application_id: str) -> Application | None:
        rows = self._run("SELECT data FROM applications WHERE id = ?", (application_id,))
        return Application.model_validate_json(rows[0][0]) if rows else None

    def list(self) -> list[Application]:
        rows = self._run("SELECT data FROM applications")
        applications = [Application.model_validate_json(row[0]) for row in rows]
        # Legacy records without a creation date follow dated records.
        return sorted(applications, key=lambda a: (
            a.created_at is None,
            a.created_at.timestamp() if a.created_at else 0,
            a.id,
        ))

    def delete(self, application_id: str) -> None:
        self._run("DELETE FROM document_files WHERE application_id = ?", (application_id,))
        self._run("DELETE FROM applications WHERE id = ?", (application_id,))

    def save_file(
        self,
        application_id: str,
        document_id: str,
        filename: str,
        media_type: str,
        content: bytes,
    ) -> None:
        self._run(
            "INSERT OR REPLACE INTO document_files VALUES (?, ?, ?, ?, ?)",
            (document_id, application_id, filename, media_type, content),
        )

    def get_file(self, application_id: str, document_id: str) -> tuple[str, str, bytes] | None:
        rows = self._run(
            "SELECT filename, media_type, content FROM document_files WHERE application_id = ? AND document_id = ?",
            (application_id, document_id),
        )
        return (rows[0][0], rows[0][1], bytes(rows[0][2])) if rows else None

    def delete_file(self, document_id: str) -> None:
        self._run("DELETE FROM document_files WHERE document_id = ?", (document_id,))


store = ApplicationStore(os.getenv("N7_DB", DEFAULT_PATH))
