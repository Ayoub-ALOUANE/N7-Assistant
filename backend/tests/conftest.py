import os
import tempfile
from pathlib import Path

import pytest

# Tests use their own database, set before the app is imported.
os.environ["N7_DB"] = str(Path(tempfile.mkdtemp()) / "test.db")
# The assistant answers without the LLM in tests: answers must be deterministic.
os.environ.setdefault("RAG_LLM", "off")

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import User, get_current_user, require_student, require_validator  # noqa: E402
from app.main import app  # noqa: E402

AUTH_DEPENDENCIES = (get_current_user, require_student, require_validator)
TEST_USER = User(username="test", display_name="Validateur", role="validator")


def _test_user() -> User:
    return TEST_USER


@pytest.fixture(autouse=True)
def bypass_demo_authentication():
    """Keep the existing API tests focused on business rules."""
    for dependency in AUTH_DEPENDENCIES:
        app.dependency_overrides[dependency] = _test_user
    yield
    for dependency in AUTH_DEPENDENCIES:
        app.dependency_overrides.pop(dependency, None)


@pytest.fixture
def real_auth():
    """Restore real authentication checks for the duration of a test."""
    removed = {
        dependency: app.dependency_overrides.pop(dependency)
        for dependency in AUTH_DEPENDENCIES
        if dependency in app.dependency_overrides
    }
    yield
    app.dependency_overrides.update(removed)


@pytest.fixture
def anon_client(real_auth):
    return TestClient(app)
