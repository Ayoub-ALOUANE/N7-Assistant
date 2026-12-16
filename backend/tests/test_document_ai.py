import random
from io import BytesIO

import pytest
import yaml

from app.config import DATA_DIR
from app.contracts import DocumentType
from app.modules.document_ai.classifier import classify
from app.modules.document_ai.extractor import match_label
from app.modules.document_ai.service import analyze_document
from app.modules.document_ai.synthetic import make_record, render
from app.modules.rag.retriever import search
from app.store import ApplicationStore

QUESTIONS = yaml.safe_load(
    (DATA_DIR / "evaluation" / "questions.yaml").read_text(encoding="utf-8")
)


def image_bytes(lines, kind="PNG") -> bytes:
    buffer = BytesIO()
    render(lines, random.Random(3)).save(buffer, kind)
    return buffer.getvalue()


@pytest.mark.parametrize("kind,name", [("PNG", "a.png"), ("PDF", "scan.pdf")])
def test_reads_image_and_scanned_pdf(kind, name):
    lines, expected = make_record(DocumentType.CIN, random.Random(5))
    result = analyze_document(name, image_bytes(lines, kind))
    assert result.document_type == DocumentType.CIN
    assert result.fields["numero_cin"].value == expected["numero_cin"]
    left, top, right, bottom = result.fields["numero_cin"].box
    assert 0 <= left < right <= 1 and 0 <= top < bottom <= 1


def test_label_matching_survives_lost_accents():
    assert match_label("Prnom")[0] == "prenom"
    assert match_label("Prønom")[0] == "prenom"
    assert match_label("Numro CIN")[0] == "numero_cin"
    assert match_label("Total")[0] is None


@pytest.mark.parametrize("doc_type", list(DocumentType))
def test_classifier(doc_type):
    text = "\n".join(make_record(doc_type, random.Random(99))[0])
    assert classify(text)[0] == doc_type


def test_broken_image_gives_a_warning():
    result = analyze_document("x.png", b"not an image")
    assert result.document_type == DocumentType.UNKNOWN and result.warnings


@pytest.mark.parametrize("item", QUESTIONS, ids=lambda item: item["section"])
def test_retrieval(item):
    assert search(item["procedure"], item["question"])[0].section == item["section"]


def test_dossier_survives_restart_and_can_be_erased(tmp_path):
    path = tmp_path / "s.db"
    created = ApplicationStore(path).create("bourse")
    assert ApplicationStore(path).get(created.id) == created
    ApplicationStore(path).delete(created.id)
    assert ApplicationStore(path).get(created.id) is None
