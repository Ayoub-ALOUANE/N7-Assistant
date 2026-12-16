"""Keyword baseline. Owner: student 1. Replace with a CNN / LayoutLM model
and keep the same signature. Keep this baseline to compare accuracy."""
from app.contracts import DocumentType
from app.text import normalize

KEYWORDS: dict[DocumentType, list[str]] = {
    DocumentType.CIN: ["carte nationale", "identite"],
    DocumentType.CERTIFICAT_SCOLARITE: ["certificat de scolarite", "inscrit"],
    DocumentType.ATTESTATION_REVENUS: ["attestation de revenu", "revenu annuel"],
    DocumentType.RELEVE_NOTES: ["releve de notes", "moyenne"],
    DocumentType.DIPLOME: ["diplome"],
    DocumentType.CONVENTION_STAGE: ["convention de stage"],
}


def classify(text: str) -> tuple[DocumentType, float]:
    haystack = normalize(text)
    scores = {
        doc_type: sum(word in haystack for word in words) / len(words)
        for doc_type, words in KEYWORDS.items()
    }
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return DocumentType.UNKNOWN, 0.0
    return best, round(0.5 + 0.45 * scores[best], 2)
