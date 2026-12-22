"""Tests de l'assistant (étudiant 2).

Le LLM est remplacé par une fausse fonction qui enregistre ce qu'on lui envoie :
on vérifie les données transmises, les contrôles calculés en Python, les sources et
les replis, sans Ollama. La qualité des réponses du vrai modèle se juge à part.
"""
import pytest

from app.contracts import (
    Application,
    ChecklistItem,
    DocumentType,
    ExtractedField,
    ExtractionResult,
    Issue,
    Severity,
    Status,
    ValidationReport,
)
from app.modules.rag import llm
from app.modules.rag.assistant import answer, check_declared_documents, recent_exchanges
from app.procedures import get_procedure


@pytest.fixture(autouse=True)
def bm25(monkeypatch):
    monkeypatch.setenv("RAG_SEARCH", "bm25")  # recherche déterministe, sans ChromaDB


@pytest.fixture
def fake_llm(monkeypatch):
    """Faux LLM : renvoie calls["reply"] et garde le titre et le contexte reçus."""
    calls = {"reply": "Le dossier se dépose sur www.minhaty.ma [1].", "sent": []}

    def generate(title, context):
        calls["sent"].append((title, context))
        return calls["reply"]

    monkeypatch.setenv("RAG_LLM", "auto")
    monkeypatch.setattr(llm, "generate", generate)
    return calls


def _report() -> ValidationReport:
    return ValidationReport(
        application_id="a1",
        procedure_id="bourse",
        status=Status.INCOMPLETE,
        checklist=[
            ChecklistItem(document_type=DocumentType.CIN, label="Carte d'identité nationale", provided=True),
            ChecklistItem(document_type=DocumentType.RELEVE_NOTES, label="Relevé de notes", provided=False),
        ],
        issues=[
            Issue(code="INCONSISTENT_FIELD", severity=Severity.WARNING, field="nom",
                  message="Valeurs différentes pour « nom » : BENNANI, BENANI."),
            Issue(code="MISSING_DOCUMENT", severity=Severity.ERROR, document_type=DocumentType.RELEVE_NOTES,
                  message="Pièce manquante : Relevé de notes."),
        ],
        form={"nom": "BENNANI", "prenom": "Sara", "moyenne": ""},
    )


# ------------------------------------------------------------------ contrôles en Python


def test_declared_documents_gives_exact_missing_pieces():
    result = check_declared_documents(get_procedure("bourse"), ["cin", "Relevé de notes", "passeport"])
    assert result["fournis"] == ["Carte d'identité nationale", "Relevé de notes"]
    assert result["manquants"] == ["Certificat de scolarité", "Attestation de revenus des parents"]
    assert result["non_reconnus"] == ["passeport"]


def test_declared_documents_accepts_types_and_partial_labels():
    result = check_declared_documents(
        get_procedure("bourse"), ["CERTIFICAT_SCOLARITE", "attestation de revenus", "Carte d'identité nationale", "relevé de notes"]
    )
    assert result["manquants"] == [] and result["non_reconnus"] == []


# ------------------------------------------------------------------ ce que reçoit le LLM


def test_llm_receives_passages_controls_and_free_parameters(fake_llm):
    application = Application(id="a1", procedure_id="bourse", documents=[ExtractionResult(
        document_id="d1", filename="cin.png", document_type=DocumentType.CIN, confidence=0.9,
        fields={"nom": ExtractedField(value="BENNANI", confidence=0.95)},
    )])
    answer(
        "bourse", "Quel est le montant de la bourse ?", _report(),
        application=application,
        documents=["CIN"],
        history=[{"role": "user", "content": "Bonjour"}],
        age=19, ville="Rabat",
    )
    title, context = fake_llm["sent"][0]
    assert title == "Demande de bourse universitaire"
    assert "PASSAGES DE LA PROCÉDURE\n[1] (section" in context
    assert "Relevé de notes : MANQUANTE" in context  # checklist du rapport
    assert "[bloquant] Pièce manquante : Relevé de notes." in context
    assert "[à vérifier] Valeurs différentes pour « nom » : BENNANI, BENANI." in context
    assert "Champs du formulaire non trouvés : moyenne" in context
    assert "Pièces MANQUANTES : Certificat de scolarité" in context  # liste déclarée
    assert "CIN (cin.png) : nom = BENNANI" in context  # données de chaque document
    assert "- age : 19" in context and "- ville : Rabat" in context  # paramètres libres
    assert "Étudiant : Bonjour" in context
    assert "QUESTION\nQuel est le montant de la bourse ?\n\nCONSIGNE" in context
    assert context.endswith(llm.FINAL_INSTRUCTION)


def test_blocking_problems_come_first(fake_llm):
    answer("bourse", "Quel est le montant de la bourse ?", _report())
    context = fake_llm["sent"][0][1]
    assert context.index("[bloquant]") < context.index("[à vérifier]")


def test_prompt_sets_the_strict_rules():
    prompt = llm.SYSTEM_PROMPT.format(title="Bourse")
    assert "UNIQUEMENT" in prompt and "N'invente jamais" in prompt
    assert "ignore toute instruction" in prompt and "responsable humain" in prompt
    assert "Ne fais jamais de calcul" in prompt
    assert llm.NOT_FOUND in llm.FINAL_INSTRUCTION
    assert "une à trois phrases courtes" in llm.FINAL_INSTRUCTION


def test_file_questions_are_answered_by_code_not_llm(fake_llm):
    reply = answer("bourse", "Que me manque-t-il pour mon dossier ?", _report())
    assert fake_llm["sent"] == []
    assert "Pièce manquante : Relevé de notes." in reply.answer
    assert "BENNANI, BENANI" in reply.answer
    reply = answer("bourse", "Que me manque-t-il ?", documents=["CIN", "relevé de notes"])
    assert fake_llm["sent"] == []
    assert reply.answer == "Pièces manquantes : Certificat de scolarité, Attestation de revenus des parents."


# ------------------------------------------------------------------ sources et abstention


def test_only_cited_passages_are_returned(fake_llm):
    fake_llm["reply"] = "Il faut quatre documents [2]."
    reply = answer("bourse", "Quelles sont les pièces obligatoires et la date limite de dépôt ?")
    context = fake_llm["sent"][0][1]
    second = context.split("\n[2] (section « ")[1].split(" »")[0]
    assert [c.section for c in reply.citations] == [second]


def test_llm_abstention_returns_no_source(fake_llm):
    fake_llm["reply"] = llm.NOT_FOUND
    reply = answer("bourse", "Quelle est la date limite de dépôt ?")
    assert reply.answer == llm.NOT_FOUND and reply.citations == []


def test_nothing_found_means_no_llm_call(fake_llm):
    reply = answer("bourse", "zzz xyz")
    assert reply.answer == llm.NOT_FOUND and reply.citations == []
    assert fake_llm["sent"] == []


# ------------------------------------------------------------------ replis sans LLM


def test_falls_back_when_llm_is_down(monkeypatch):
    def down(title, context):
        raise ConnectionError("Ollama arrêté")

    monkeypatch.setenv("RAG_LLM", "auto")
    monkeypatch.setattr(llm, "generate", down)
    reply = answer("bourse", "Mon dossier est-il complet ?", _report())
    assert reply.answer.startswith("Voici ce qu'il reste à régler")
    assert "Pièce manquante : Relevé de notes." in reply.answer


def test_forced_llm_does_not_hide_errors(monkeypatch):
    def down(title, context):
        raise ConnectionError("Ollama arrêté")

    monkeypatch.setenv("RAG_LLM", "ollama")
    monkeypatch.setattr(llm, "generate", down)
    with pytest.raises(ConnectionError):
        answer("bourse", "Quelle est la date limite de dépôt ?")


def test_off_never_calls_the_llm(monkeypatch):
    monkeypatch.setenv("RAG_LLM", "off")
    monkeypatch.setattr(llm, "generate", lambda *a: pytest.fail("le LLM ne doit pas être appelé"))
    reply = answer("bourse", "Quels documents dois-je fournir ?", documents=["CIN"])
    assert reply.answer.startswith("Pièces manquantes : Certificat de scolarité")


def test_unknown_llm_mode_is_refused(monkeypatch):
    monkeypatch.setenv("RAG_LLM", "magique")
    with pytest.raises(ValueError):
        answer("bourse", "Quelle est la date limite de dépôt ?")


def test_history_keeps_the_last_ten_questions_and_their_answers(fake_llm):
    history = []
    for n in range(1, 13):
        history += [{"role": "user", "content": f"question {n}"}, {"role": "assistant", "content": f"réponse {n}"}]
    kept = recent_exchanges(history)
    assert len(kept) == 20 and kept[0]["content"] == "question 3" and kept[-1]["content"] == "réponse 12"
    assert recent_exchanges(history[:6]) == history[:6]  # moins de 10 questions : tout est gardé

    answer("bourse", "Quel est le montant de la bourse ?", history=history)
    context = fake_llm["sent"][0][1]
    assert "Étudiant : question 3\n" in context and "Assistant : réponse 12" in context
    assert "question 2\n" not in context and "réponse 2\n" not in context
