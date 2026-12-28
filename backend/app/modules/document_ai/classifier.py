"""Document classification. Owner: student 1.

`classify` uses TF-IDF on character n-grams plus logistic regression, trained at
first use on synthetic text. `classify_keywords` stays as the baseline to beat.
"""
import random
from functools import lru_cache

from app.contracts import DocumentType
from app.modules.document_ai.synthetic import make_record
from app.text import normalize

MIN_CONFIDENCE = 0.5

KEYWORDS: dict[DocumentType, list[str]] = {
    DocumentType.CIN: ["carte nationale", "identite"],
    DocumentType.CERTIFICAT_SCOLARITE: ["certificat de scolarite", "attestation de scolarite", "attestation d'inscription", "inscrit"],
    DocumentType.ATTESTATION_REVENUS: ["attestation de revenu", "attestation de salaire", "revenu annuel"],
    DocumentType.RELEVE_NOTES: ["releve de notes", "bulletin de notes", "moyenne"],
    DocumentType.DIPLOME: ["diplome", "attestation de reussite"],
    DocumentType.CONVENTION_STAGE: ["convention de stage"],
}

TITLE_KEYWORDS: list[tuple[DocumentType, tuple[str, ...]]] = [
    (DocumentType.CIN, ("carte nationale d'identite", "carte nationale didentite", "carte nationale", "royaume du maroc")),
    (DocumentType.CERTIFICAT_SCOLARITE, ("certificat de scolarite", "attestation de scolarite", "attestation d'inscription", "attestation dinscription")),
    (DocumentType.ATTESTATION_REVENUS, ("attestation de revenu", "attestation de salaire")),
    (DocumentType.RELEVE_NOTES, ("releve de notes", "bulletin de notes")),
    (DocumentType.DIPLOME, ("diplome", "attestation de reussite")),
    (DocumentType.CONVENTION_STAGE, ("convention de stage",)),
]


def classify_title_keywords(text: str) -> DocumentType | None:
    haystack = normalize(text)
    for doc_type, phrases in TITLE_KEYWORDS:
        if any(phrase in haystack for phrase in phrases):
            return doc_type
    return None


def classify_keywords(text: str) -> tuple[DocumentType, float]:
    haystack = normalize(text)
    scores = {
        doc_type: sum(word in haystack for word in words) / len(words)
        for doc_type, words in KEYWORDS.items()
    }
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return DocumentType.UNKNOWN, 0.0
    return best, round(0.5 + 0.45 * scores[best], 2)


def _damage(text: str, rng: random.Random) -> str:
    """Drop random lines and characters, as a bad scan would."""
    lines = [line for line in text.splitlines() if rng.random() > 0.15]
    return "".join(c for c in "\n".join(lines) if rng.random() > 0.04)


@lru_cache
def _model():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline

    rng = random.Random(7)
    texts, labels = [], []
    for doc_type in DocumentType:
        for _ in range(60):
            text = "\n".join(make_record(doc_type, rng)[0])
            texts.append(normalize(_damage(text, rng)))
            labels.append(doc_type.value)
    model = make_pipeline(
        TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True),
        LogisticRegression(C=20, max_iter=2000),
    )
    return model.fit(texts, labels)


def classify(text: str) -> tuple[DocumentType, float]:
    if not text.strip():
        return DocumentType.UNKNOWN, 0.0
    if matched := classify_title_keywords(text):
        return matched, 0.95
    model = _model()
    probabilities = model.predict_proba([normalize(text)])[0]
    best = probabilities.argmax()
    confidence = round(float(probabilities[best]), 2)
    return DocumentType(model.classes_[best]), confidence
