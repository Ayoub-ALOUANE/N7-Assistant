"""Assistant : une seule méthode, answer(), pour poser une question. Owner: student 2.

Ce que fait answer() :
1. cherche les passages de la procédure qui répondent (retriever.search) ;
2. rassemble les contrôles du dossier, tous calculés en Python et donc fiables :
   - le rapport de validation (module de l'étudiant 3) : pièces manquantes, champs
     introuvables, noms et prénoms différents d'un document à l'autre, dates non valables ;
   - les pièces manquantes d'une liste de documents déclarée par l'utilisateur ;
3. question sur le dossier ("que me manque-t-il ?") : la réponse est écrite par le code,
   à partir de ces contrôles. Un modèle de 3B testé sur ces questions oubliait des pièces
   manquantes : ici, la fiabilité doit être totale ;
4. question sur la procédure : le LLM (llm.py) répond en peu de mots, uniquement à partir
   des passages et des données du dossier, et cite ses sources.

Le LLM ne décide jamais (ADR-0002) : il reformule des faits déjà vérifiés.
Sans LLM (RAG_LLM=off, Ollama arrêté, CI), la réponse est construite sans lui,
à partir des mêmes données : l'assistant répond toujours.
"""
import logging
import re
import time

from app.contracts import Application, ChatResponse, Citation, Severity, Status, ValidationReport
from app.modules.rag import llm
from app.modules.rag.retriever import search
from app.procedures import get_procedure
from app.text import normalize

log = logging.getLogger(__name__)
timing_log = logging.getLogger("n7.timing")

PASSAGES = 3  # passages de la procédure donnés au LLM
HISTORY_EXCHANGES = 10  # dernières questions de l'étudiant, avec leurs réponses, données au LLM
MAX_VALUE = 300  # longueur maximale d'une valeur libre recopiée dans le prompt

FILE_STATE_WORDS = ("dossier", "manque", "manquant", "incomplet", "etat", "erreur", "document", "piece")
GREETING_WORDS = {"bonjour", "bonsoir", "salut", "coucou", "hello", "hi", "salam"}
THANKS_WORDS = {"merci", "remercie", "parfait", "super", "nickel", "top", "ok", "daccord"}
STATUS_TEXT = {
    Status.INCOMPLETE: "INCOMPLET : au moins un problème bloquant",
    Status.BLOCKED: "BLOQUÉ : une anomalie empêche la validation",
    Status.READY_FOR_REVIEW: "complet selon les contrôles automatiques, en attente de validation par un responsable",
    Status.APPROVED: "validé par un responsable",
}
_warned: set[str] = set()


def _smalltalk_reply(question: str) -> str | None:
    tokens = set(re.findall(r"[a-z]+", normalize(question)))
    if not tokens or len(tokens) > 4:
        return None
    if tokens & THANKS_WORDS:
        return "Avec plaisir ! N'hésitez pas si vous avez d'autres questions sur votre dossier."
    if tokens & GREETING_WORDS:
        return "Bonjour ! Posez-moi vos questions sur la démarche ou importez vos documents."
    return None


def _clean_llm_output(text: str) -> str:
    cleaned_lines = []
    for line in text.splitlines():
        upper = line.strip().upper()
        if upper.startswith(("CONSIGNE", "PASSAGES DE LA PROC", "QUESTION", "RÈGLES", "REGLES")):
            break
        cleaned_lines.append(line)
    out = "\n".join(cleaned_lines).strip()
    return out or llm.NOT_FOUND


def answer(
    procedure_id: str,
    question: str,
    report: ValidationReport | None = None,
    *,
    application: Application | None = None,
    documents: list[str] | None = None,
    history: list[dict] | None = None,
    **extra,
) -> ChatResponse:
    """Répond à une question sur une procédure."""
    if reply := _smalltalk_reply(question):
        return ChatResponse(answer=reply, citations=[])

    procedure = get_procedure(procedure_id)
    declared = check_declared_documents(procedure, documents) if documents is not None else None
    r0 = time.perf_counter()
    passages = _passages(procedure_id, question, report)
    rag_ms = (time.perf_counter() - r0) * 1000

    # Rien à dire : pas de passage et pas de dossier. On s'abstient sans appeler le LLM.
    if not passages and report is None and declared is None and application is None:
        return ChatResponse(answer=llm.NOT_FOUND, citations=[])

    mode = llm.llm_mode()
    # Question sur l'état du dossier : réponse exacte calculée par le code, sans LLM.
    if _about_file(question) and (report is not None or declared is not None):
        timing_log.info("rag=%.1fms llm=0.0ms (deterministic)", rag_ms)
        return _answer_without_llm(procedure_id, question, passages, report, declared)
    if mode != "off":
        context = build_context(question, passages, report, application, declared, history, extra)
        try:
            l0 = time.perf_counter()
            text = _clean_llm_output(llm.generate(procedure["title"], context))
            llm_ms = (time.perf_counter() - l0) * 1000
            timing_log.info("rag=%.1fms llm=%.1fms", rag_ms, llm_ms)
            return ChatResponse(answer=text, citations=_cited(text, passages))
        except Exception as error:  # noqa: BLE001 - Ollama arrêté, modèle absent, délai dépassé…
            if mode == "ollama":
                raise
            if str(type(error)) not in _warned:
                _warned.add(str(type(error)))
                log.warning("LLM indisponible (%s) : réponse construite sans LLM.", error)
    return _answer_without_llm(procedure_id, question, passages, report, declared)


def stream_answer(
    procedure_id: str,
    question: str,
    report: ValidationReport | None = None,
    *,
    application: Application | None = None,
    documents: list[str] | None = None,
    history: list[dict] | None = None,
    **extra,
):
    """Générateur d'événements JSON-line: {'type':'token','text':...} puis {'type':'done','answer':...,'citations':...}."""
    import json

    if reply := _smalltalk_reply(question):
        resp = ChatResponse(answer=reply, citations=[])
        yield json.dumps({"type": "done", **resp.model_dump()}, ensure_ascii=False) + "\n"
        return

    procedure = get_procedure(procedure_id)
    declared = check_declared_documents(procedure, documents) if documents is not None else None
    r0 = time.perf_counter()
    passages = _passages(procedure_id, question, report)
    rag_ms = (time.perf_counter() - r0) * 1000

    if not passages and report is None and declared is None and application is None:
        resp = ChatResponse(answer=llm.NOT_FOUND, citations=[])
        yield json.dumps({"type": "done", **resp.model_dump()}, ensure_ascii=False) + "\n"
        return

    mode = llm.llm_mode()
    if _about_file(question) and (report is not None or declared is not None):
        timing_log.info("rag=%.1fms llm=0.0ms (deterministic)", rag_ms)
        resp = _answer_without_llm(procedure_id, question, passages, report, declared)
        yield json.dumps({"type": "done", **resp.model_dump()}, ensure_ascii=False) + "\n"
        return

    if mode != "off":
        context = build_context(question, passages, report, application, declared, history, extra)
        try:
            l0 = time.perf_counter()
            chunks: list[str] = []
            for token in llm.stream_generate(procedure["title"], context):
                chunks.append(token)
                yield json.dumps({"type": "token", "text": token}, ensure_ascii=False) + "\n"
            text = _clean_llm_output("".join(chunks))
            llm_ms = (time.perf_counter() - l0) * 1000
            timing_log.info("rag=%.1fms llm=%.1fms (stream)", rag_ms, llm_ms)
            resp = ChatResponse(answer=text, citations=_cited(text, passages))
            yield json.dumps({"type": "done", **resp.model_dump()}, ensure_ascii=False) + "\n"
            return
        except Exception as error:  # noqa: BLE001
            if mode == "ollama":
                raise
            if str(type(error)) not in _warned:
                _warned.add(str(type(error)))
                log.warning("LLM indisponible (%s) : réponse construite sans LLM.", error)

    resp = _answer_without_llm(procedure_id, question, passages, report, declared)
    yield json.dumps({"type": "done", **resp.model_dump()}, ensure_ascii=False) + "\n"
    if mode != "off":
        context = build_context(question, passages, report, application, declared, history, extra)
        try:
            l0 = time.perf_counter()
            text = llm.generate(procedure["title"], context)
            llm_ms = (time.perf_counter() - l0) * 1000
            timing_log.info("rag=%.1fms llm=%.1fms", rag_ms, llm_ms)
            return ChatResponse(answer=text, citations=_cited(text, passages))
        except Exception as error:  # noqa: BLE001 - Ollama arrêté, modèle absent, délai dépassé…
            if mode == "ollama":
                raise
            if str(type(error)) not in _warned:
                _warned.add(str(type(error)))
                log.warning("LLM indisponible (%s) : réponse construite sans LLM.", error)
    return _answer_without_llm(procedure_id, question, passages, report, declared)


def stream_answer(
    procedure_id: str,
    question: str,
    report: ValidationReport | None = None,
    *,
    application: Application | None = None,
    documents: list[str] | None = None,
    history: list[dict] | None = None,
    **extra,
):
    """Générateur d'événements JSON-line: {'type':'token','text':...} puis {'type':'done','answer':...,'citations':...}."""
    import json

    procedure = get_procedure(procedure_id)
    declared = check_declared_documents(procedure, documents) if documents is not None else None
    r0 = time.perf_counter()
    passages = _passages(procedure_id, question, report)
    rag_ms = (time.perf_counter() - r0) * 1000

    if not passages and report is None and declared is None and application is None:
        resp = ChatResponse(answer=llm.NOT_FOUND, citations=[])
        yield json.dumps({"type": "done", **resp.model_dump()}, ensure_ascii=False) + "\n"
        return

    mode = llm.llm_mode()
    if _about_file(question) and (report is not None or declared is not None):
        timing_log.info("rag=%.1fms llm=0.0ms (deterministic)", rag_ms)
        resp = _answer_without_llm(procedure_id, question, passages, report, declared)
        yield json.dumps({"type": "done", **resp.model_dump()}, ensure_ascii=False) + "\n"
        return

    if mode != "off":
        context = build_context(question, passages, report, application, declared, history, extra)
        try:
            l0 = time.perf_counter()
            chunks: list[str] = []
            for token in llm.stream_generate(procedure["title"], context):
                chunks.append(token)
                yield json.dumps({"type": "token", "text": token}, ensure_ascii=False) + "\n"
            text = "".join(chunks).strip()
            llm_ms = (time.perf_counter() - l0) * 1000
            timing_log.info("rag=%.1fms llm=%.1fms (stream)", rag_ms, llm_ms)
            resp = ChatResponse(answer=text, citations=_cited(text, passages))
            yield json.dumps({"type": "done", **resp.model_dump()}, ensure_ascii=False) + "\n"
            return
        except Exception as error:  # noqa: BLE001
            if mode == "ollama":
                raise
            if str(type(error)) not in _warned:
                _warned.add(str(type(error)))
                log.warning("LLM indisponible (%s) : réponse construite sans LLM.", error)

    resp = _answer_without_llm(procedure_id, question, passages, report, declared)
    yield json.dumps({"type": "done", **resp.model_dump()}, ensure_ascii=False) + "\n"


# ------------------------------------------------------------------ contrôles en Python


def check_declared_documents(procedure: dict, documents: list[str]) -> dict[str, list[str]]:
    """Compare les documents déclarés par l'étudiant aux pièces exigées par rules.yaml.

    Renvoie {"fournis": [...], "manquants": [...], "non_reconnus": [...]} avec les
    libellés officiels de rules.yaml. Calcul exact, sans LLM.
    """
    provided, unknown = set(), []
    for item in documents:
        rule = _match_rule(procedure["documents"], item)
        if rule:
            provided.add(rule["type"])
        elif item.strip():
            unknown.append(item.strip())
    return {
        "fournis": [r["label"] for r in procedure["documents"] if r["type"] in provided],
        "manquants": [r["label"] for r in procedure["documents"] if r["type"] not in provided],
        "non_reconnus": unknown,
    }


def _match_rule(rules: list[dict], item: str) -> dict | None:
    """Trouve la pièce de rules.yaml qui correspond à un nom donné par l'étudiant :
    son type ("CIN", "RELEVE_NOTES"), son libellé, ou une partie assez longue du libellé."""
    wanted = normalize(item).replace("_", " ")
    if not wanted:
        return None
    for rule in rules:
        label = normalize(rule["label"])
        names = {normalize(rule["type"]).replace("_", " "), label}
        if wanted in names or (len(wanted) >= 6 and (wanted in label or label in wanted)):
            return rule
    return None


# ------------------------------------------------------------------ données pour le LLM


def _passages(procedure_id: str, question: str, report: ValidationReport | None) -> list[Citation]:
    """Passages qui répondent à la question, puis les règles liées aux problèmes du dossier."""
    found = list(search(procedure_id, question, limit=PASSAGES))
    if report and report.issues and _about_file(question):
        for citation in _rule_passages(procedure_id, report):
            if citation.section not in {c.section for c in found}:
                found.append(citation)
    return found


def _rule_passages(procedure_id: str, report: ValidationReport) -> list[Citation]:
    """Les sections de la procédure qui justifient les problèmes du dossier."""
    topics = ["pièces obligatoires"]
    codes = {issue.code for issue in report.issues}
    if "EXPIRED_DOCUMENT" in codes:
        topics.append("validité des documents")
    if "INCONSISTENT_FIELD" in codes:
        topics.append("critères de validation")
    return [c for topic in topics for c in search(procedure_id, topic, limit=1)]


def build_context(
    question: str,
    passages: list[Citation],
    report: ValidationReport | None,
    application: Application | None,
    declared: dict[str, list[str]] | None,
    history: list[dict] | None,
    extra: dict,
) -> str:
    """Le message envoyé au LLM : des blocs titrés, puis la question."""
    blocks = []
    if passages:
        blocks.append("PASSAGES DE LA PROCÉDURE\n" + "\n".join(
            f"[{n}] (section « {c.section} ») {c.excerpt}" for n, c in enumerate(passages, start=1)
        ))
    else:
        blocks.append("PASSAGES DE LA PROCÉDURE\n(aucun passage ne correspond à la question)")
    if report is not None:
        blocks.append(_report_block(report))
    if declared is not None:
        blocks.append(
            "DOCUMENTS DÉCLARÉS PAR L'ÉTUDIANT (comparaison exacte avec les pièces exigées)\n"
            f"- Pièces fournies : {_join(declared['fournis'])}\n"
            f"- Pièces MANQUANTES : {_join(declared['manquants'])}\n"
            f"- Documents non reconnus : {_join(declared['non_reconnus'])}"
        )
    if application is not None and application.documents:
        blocks.append(_documents_block(application))
    if extra:
        blocks.append("INFORMATIONS DONNÉES PAR L'ÉTUDIANT (non vérifiées)\n" + "\n".join(
            f"- {key} : {_clip(value)}" for key, value in extra.items()
        ))
    if history:
        blocks.append("CONVERSATION PRÉCÉDENTE\n" + "\n".join(
            f"- {'Étudiant' if m.get('role') == 'user' else 'Assistant'} : {_clip(m.get('content', ''))}"
            for m in recent_exchanges(history)
        ))
    blocks.append(f"QUESTION\n{_clip(question, 1000)}")
    blocks.append(llm.FINAL_INSTRUCTION)
    return "\n\n".join(blocks)


def recent_exchanges(history: list[dict], exchanges: int = HISTORY_EXCHANGES) -> list[dict]:
    """Les `exchanges` dernières questions de l'étudiant et tout ce qui les suit (les réponses)."""
    questions = [i for i, m in enumerate(history) if m.get("role") == "user"]
    if len(questions) <= exchanges:
        return history
    return history[questions[-exchanges]:]


def _report_block(report: ValidationReport) -> str:
    lines = [
        "CONTRÔLES DU DOSSIER (calculés par le système : exacts)",
        f"- Statut : {STATUS_TEXT.get(report.status, report.status.value)}",
        "- Pièces exigées :",
        *(f"  - {item.label} : {'fournie' if item.provided else 'MANQUANTE'}" for item in report.checklist),
    ]
    if report.issues:
        lines.append("- Problèmes :")
        for issue in sorted(report.issues, key=lambda i: i.severity != Severity.ERROR):
            level = "bloquant" if issue.severity == Severity.ERROR else "à vérifier"
            lines.append(f"  - [{level}] {issue.message}")
    else:
        lines.append("- Problèmes : aucun")
    filled = {k: v for k, v in report.form.items() if v}
    empty = [k for k, v in report.form.items() if not v]
    if filled:
        lines.append("- Formulaire prérempli : " + "; ".join(f"{k} = {_clip(v, 80)}" for k, v in filled.items()))
    if empty:
        lines.append("- Champs du formulaire non trouvés : " + ", ".join(empty))
    return "\n".join(lines)


def _documents_block(application: Application) -> str:
    lines = ["DONNÉES DES DOCUMENTS (lues automatiquement, peuvent contenir des erreurs de lecture)"]
    for document in application.documents:
        fields = "; ".join(f"{name} = {_clip(f.value, 80)}" for name, f in document.fields.items())
        lines.append(f"- {document.document_type.value} ({_clip(document.filename, 80)}) : {fields or 'aucun champ lu'}")
    return "\n".join(lines)


def _cited(text: str, passages: list[Citation]) -> list[Citation]:
    """Sources de la réponse : les passages cités [n] par le LLM. Aucune si le LLM s'abstient."""
    if llm.NOT_FOUND in text:
        return []
    numbers = {int(n) for n in re.findall(r"\[(\d+)\]", text)}
    cited = [c for n, c in enumerate(passages, start=1) if n in numbers]
    return cited or passages


# ------------------------------------------------------------------ sans LLM


def _answer_without_llm(
    procedure_id: str,
    question: str,
    passages: list[Citation],
    report: ValidationReport | None,
    declared: dict[str, list[str]] | None,
) -> ChatResponse:
    """Réponse construite sans LLM, avec les mêmes faits (utilisée en secours et en CI)."""
    if report and _about_file(question):
        if report.issues:
            text = "Voici ce qu'il reste à régler : " + " ".join(i.message for i in report.issues)
        else:
            text = "Votre dossier est complet. Il doit encore être validé par un responsable."
        # Les sources sont les règles derrière la réponse, pas les mots de la question.
        return ChatResponse(answer=text, citations=_rule_passages(procedure_id, report))
    if declared is not None:
        missing = declared["manquants"]
        text = ("Pièces manquantes : " + ", ".join(missing) + ".") if missing else \
            "Toutes les pièces exigées figurent dans votre liste. Le dossier doit encore être vérifié."
        if declared["non_reconnus"]:
            text += " Documents non reconnus : " + ", ".join(declared["non_reconnus"]) + "."
        return ChatResponse(answer=text, citations=search(procedure_id, "pièces obligatoires", limit=1))
    if passages:
        return ChatResponse(
            answer=f"Selon la section « {passages[0].section} » : {passages[0].excerpt}",
            citations=passages[:2],
        )
    return ChatResponse(answer=llm.NOT_FOUND, citations=[])


def _about_file(question: str) -> bool:
    return any(word in normalize(question) for word in FILE_STATE_WORDS)


def _join(items: list[str]) -> str:
    return ", ".join(items) if items else "aucune"


def _clip(value, limit: int = MAX_VALUE) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit] + "…"
