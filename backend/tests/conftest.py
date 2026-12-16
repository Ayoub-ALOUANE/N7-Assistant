import os
import tempfile
from pathlib import Path

# Tests use their own database, set before the app is imported.
os.environ["N7_DB"] = str(Path(tempfile.mkdtemp()) / "test.db")
