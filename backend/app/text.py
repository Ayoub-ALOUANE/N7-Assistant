import unicodedata


def normalize(value: str) -> str:
    """Lowercase, strip accents and collapse spaces."""
    decomposed = unicodedata.normalize("NFKD", value.replace("’", "'"))
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(plain.lower().split())
