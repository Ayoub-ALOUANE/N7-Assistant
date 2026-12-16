"""Turn the demo text documents into PNG images, to try the OCR."""
import random

from app.config import DATA_DIR
from app.modules.document_ai.synthetic import render


def main() -> None:
    source = DATA_DIR / "samples" / "bourse"
    target = source / "png"
    target.mkdir(exist_ok=True)
    for path in sorted(source.glob("*.txt")):
        lines = path.read_text(encoding="utf-8").splitlines()
        render(lines, random.Random(1), noisy=False).save(target / f"{path.stem}.png")
    print(f"Images written to {target}")


if __name__ == "__main__":
    main()
