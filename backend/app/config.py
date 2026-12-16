import os
from pathlib import Path

DATA_DIR = Path(os.getenv("N7_DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {".txt", ".pdf", ".png", ".jpg", ".jpeg"}
CONFIDENCE_THRESHOLD = 0.6
