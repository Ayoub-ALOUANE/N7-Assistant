"""Dialogue. Owner: student 2. Today: answers quote the corpus. Next: let an
LLM rephrase the retrieved passages, never invent requirements."""
from app.contracts import ChatResponse, ValidationReport
from app.modules.rag.retriever import search
from app.text import normalize

FILE_STATE_WORDS = ("dossier", "manque", "manquant", "incomplet", "etat", "erreur")


def answer(procedure_id: str, question: str, report: ValidationReport | None) -> ChatResponse:
    citations = search(procedure_id, question)
    about_file = any(word in normalize(question) for word in FILE_STATE_WORDS)
    if report and about_file:
        if report.issues:
            text = "Voici ce qu'il reste à régler : " + " ".join(i.message for i in report.issues)
        else:
            text = "Votre dossier est complet. Il doit encore être validé par un responsable."
        # Cite the rules behind the answer, not whatever matches the question's words.
        topics = ["pièces obligatoires"]
        codes = {issue.code for issue in report.issues}
        if "EXPIRED_DOCUMENT" in codes:
            topics.append("validité des documents")
        if "INCONSISTENT_FIELD" in codes:
            topics.append("critères de validation")
        citations = [c for topic in topics for c in search(procedure_id, topic, limit=1)]
    elif citations:
        text = f"Selon la section « {citations[0].section} » : {citations[0].excerpt}"
    else:
        text = "Je n'ai pas trouvé cette information dans la procédure."
    return ChatResponse(answer=text, citations=citations)
