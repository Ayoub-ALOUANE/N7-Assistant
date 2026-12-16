"""Loads procedure rules from data/procedures/<id>/rules.yaml."""
from functools import lru_cache

import yaml

from app.config import DATA_DIR


@lru_cache
def load_procedures() -> dict[str, dict]:
    procedures = {}
    for path in sorted((DATA_DIR / "procedures").glob("*/rules.yaml")):
        rules = yaml.safe_load(path.read_text(encoding="utf-8"))
        procedures[rules["id"]] = rules
    return procedures


def get_procedure(procedure_id: str) -> dict:
    procedures = load_procedures()
    if procedure_id not in procedures:
        raise KeyError(f"Unknown procedure: {procedure_id}")
    return procedures[procedure_id]
