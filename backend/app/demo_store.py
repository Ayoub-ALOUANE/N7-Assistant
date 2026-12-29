"""Ephemeral in-memory store for demo student sessions.
Never writes to PostgreSQL or SQLite; discarded on logout or server restart."""
from __future__ import annotations

from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4

from app.contracts import Application


class DemoSessionStore:
    def __init__(self) -> None:
        self.lock = RLock()
        self.applications: dict[str, Application] = {}
        self.files: dict[tuple[str, str], tuple[str, str, bytes]] = {}

    def create(self, procedure_id: str, owner: str | None = None) -> Application:
        now = datetime.now(timezone.utc)
        app = Application(
            id=uuid4().hex,
            procedure_id=procedure_id,
            owner=owner,
            created_at=now,
            updated_at=now,
        )
        self.save(app, touch=False)
        return app

    def save(self, application: Application, *, touch: bool = True) -> None:
        if touch:
            application.updated_at = datetime.now(timezone.utc)
        self.applications[application.id] = application.model_copy(deep=True)

    def get(self, application_id: str) -> Application | None:
        app = self.applications.get(application_id)
        return app.model_copy(deep=True) if app else None

    def list(self) -> list[Application]:
        return sorted(
            (a.model_copy(deep=True) for a in self.applications.values()),
            key=lambda a: (a.created_at is None, a.created_at.timestamp() if a.created_at else 0, a.id),
        )

    def get_by_owner_procedure(self, owner: str, procedure_id: str) -> Application | None:
        for app in self.applications.values():
            if app.owner == owner and app.procedure_id == procedure_id:
                return app.model_copy(deep=True)
        return None

    def delete(self, application_id: str) -> None:
        self.applications.pop(application_id, None)
        for key in [k for k in self.files if k[0] == application_id]:
            self.files.pop(key, None)

    def save_file(
        self,
        application_id: str,
        document_id: str,
        filename: str,
        media_type: str,
        content: bytes,
    ) -> None:
        self.files[(application_id, document_id)] = (filename, media_type, content)

    def get_file(self, application_id: str, document_id: str) -> tuple[str, str, bytes] | None:
        return self.files.get((application_id, document_id))

    def delete_file(self, document_id: str) -> None:
        for key in [k for k in self.files if k[1] == document_id]:
            self.files.pop(key, None)


class DemoStoreManager:
    def __init__(self) -> None:
        self._lock = RLock()
        self._sessions: dict[str, DemoSessionStore] = {}

    def for_session(self, sid: str) -> DemoSessionStore:
        with self._lock:
            if sid not in self._sessions:
                self._sessions[sid] = DemoSessionStore()
            return self._sessions[sid]

    def pop_session(self, sid: str) -> DemoSessionStore | None:
        with self._lock:
            return self._sessions.pop(sid, None)


demo_manager = DemoStoreManager()
