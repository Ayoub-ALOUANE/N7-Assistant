"""Application, user, and document-file persistence.
Uses PostgreSQL when DATABASE_URL is configured, otherwise SQLite (N7_DB)."""
from __future__ import annotations

import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4

from app.contracts import Application

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "n7.db"


class ApplicationStore:
    def __init__(self, path: str | Path, database_url: str | None = None) -> None:
        self.path = str(path)
        self.database_url = (database_url or "").strip()
        self.lock = RLock()
        self._init_schema()

    @property
    def _is_postgres(self) -> bool:
        return self.database_url.startswith(("postgresql://", "postgres://"))

    def _init_schema(self) -> None:
        if self._is_postgres:
            last_error: Exception | None = None
            for _ in range(15):
                try:
                    self._run(
                        "CREATE TABLE IF NOT EXISTS users ("
                        "username TEXT PRIMARY KEY, "
                        "display_name TEXT NOT NULL, "
                        "role TEXT NOT NULL, "
                        "password_hash TEXT NOT NULL, "
                        "created_at TEXT NOT NULL)"
                    )
                    self._run(
                        "CREATE TABLE IF NOT EXISTS applications ("
                        "id TEXT PRIMARY KEY, "
                        "data TEXT NOT NULL)"
                    )
                    self._run(
                        "CREATE TABLE IF NOT EXISTS document_files ("
                        "document_id TEXT PRIMARY KEY, "
                        "application_id TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE, "
                        "filename TEXT NOT NULL, "
                        "media_type TEXT NOT NULL, "
                        "content BYTEA NOT NULL)"
                    )
                    return
                except Exception as error:
                    last_error = error
                    time.sleep(1)
            if last_error is not None:
                raise last_error
        else:
            self._run(
                "CREATE TABLE IF NOT EXISTS users ("
                "username TEXT PRIMARY KEY, "
                "display_name TEXT NOT NULL, "
                "role TEXT NOT NULL, "
                "password_hash TEXT NOT NULL, "
                "created_at TEXT NOT NULL)"
            )
            self._run("CREATE TABLE IF NOT EXISTS applications (id TEXT PRIMARY KEY, data TEXT)")
            self._run(
                "CREATE TABLE IF NOT EXISTS document_files ("
                "document_id TEXT PRIMARY KEY, "
                "application_id TEXT, "
                "filename TEXT, "
                "media_type TEXT, "
                "content BLOB)"
            )

    def _run(self, sql: str, parameters: tuple = ()) -> list:
        if self._is_postgres:
            import psycopg

            pg_sql = sql.replace("?", "%s")
            with psycopg.connect(self.database_url) as connection:
                with connection.cursor() as cur:
                    cur.execute(pg_sql, parameters)
                    rows = cur.fetchall() if cur.description else []
                connection.commit()
                return rows
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("PRAGMA secure_delete = ON")
            return connection.execute(sql, parameters).fetchall()

    # ------------------------------------------------------------------
    # Users (for sign-up and persisted accounts)
    # ------------------------------------------------------------------

    def create_user(
        self,
        username: str,
        display_name: str,
        role: str,
        password_hash: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self._run(
            "INSERT INTO users (username, display_name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (username, display_name, role, password_hash, now),
        )

    def get_user(self, username: str) -> tuple[str, str, str, str] | None:
        rows = self._run(
            "SELECT username, display_name, role, password_hash FROM users WHERE username = ?",
            (username,),
        )
        if not rows:
            return None
        row = rows[0]
        return str(row[0]), str(row[1]), str(row[2]), str(row[3])

    # ------------------------------------------------------------------
    # Applications
    # ------------------------------------------------------------------

    def create(self, procedure_id: str, owner: str | None = None) -> Application:
        now = datetime.now(timezone.utc)
        application = Application(
            id=uuid4().hex,
            procedure_id=procedure_id,
            owner=owner,
            created_at=now,
            updated_at=now,
        )
        self.save(application, touch=False)
        return application

    def save(self, application: Application, *, touch: bool = True) -> None:
        if touch:
            application.updated_at = datetime.now(timezone.utc)
        if self._is_postgres:
            self._run(
                "INSERT INTO applications (id, data) VALUES (?, ?) "
                "ON CONFLICT (id) DO UPDATE SET data = EXCLUDED.data",
                (application.id, application.model_dump_json()),
            )
        else:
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

    def get_by_owner_procedure(self, owner: str, procedure_id: str) -> Application | None:
        for app in self.list():
            if app.owner == owner and app.procedure_id == procedure_id:
                return app
        return None

    def delete(self, application_id: str) -> None:
        self._run("DELETE FROM document_files WHERE application_id = ?", (application_id,))
        self._run("DELETE FROM applications WHERE id = ?", (application_id,))

    # ------------------------------------------------------------------
    # Uploaded original files
    # ------------------------------------------------------------------

    def save_file(
        self,
        application_id: str,
        document_id: str,
        filename: str,
        media_type: str,
        content: bytes,
    ) -> None:
        if self._is_postgres:
            self._run(
                "INSERT INTO document_files (document_id, application_id, filename, media_type, content) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (document_id) DO UPDATE SET "
                "application_id = EXCLUDED.application_id, "
                "filename = EXCLUDED.filename, "
                "media_type = EXCLUDED.media_type, "
                "content = EXCLUDED.content",
                (document_id, application_id, filename, media_type, content),
            )
        else:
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


store = ApplicationStore(os.getenv("N7_DB", DEFAULT_PATH), os.getenv("DATABASE_URL"))
