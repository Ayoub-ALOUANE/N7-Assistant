"""In-memory storage. Replace with PostgreSQL later (see docs/adr/0002)."""
from uuid import uuid4

from app.contracts import Application


class ApplicationStore:
    def __init__(self) -> None:
        self._items: dict[str, Application] = {}

    def create(self, procedure_id: str) -> Application:
        application = Application(id=uuid4().hex, procedure_id=procedure_id)
        self._items[application.id] = application
        return application

    def get(self, application_id: str) -> Application | None:
        return self._items.get(application_id)

    def delete(self, application_id: str) -> None:
        self._items.pop(application_id, None)


store = ApplicationStore()
