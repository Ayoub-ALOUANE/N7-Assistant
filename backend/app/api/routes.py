from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.config import ALLOWED_EXTENSIONS, MAX_UPLOAD_BYTES
from app.contracts import (
    Application,
    Approval,
    ChatRequest,
    ChatResponse,
    CreateApplication,
    DocumentFieldsUpdateResponse,
    DocumentType,
    ExtractedField,
    ExtractionResult,
    Status,
    UpdateDocumentFields,
    ValidationReport,
)
from app.modules.document_ai.service import analyze_document
from app.modules.rag import assistant
from app.modules.validation.engine import validate
from app.modules.validation.export import to_pdf
from app.procedures import get_procedure, load_procedures
from app.store import store

router = APIRouter(prefix="/api")


def get_today() -> date:
    return date.today()


def _application(application_id: str) -> Application:
    application = store.get(application_id)
    if not application:
        raise HTTPException(404, "Dossier introuvable")
    return application


def _procedure(procedure_id: str) -> dict:
    try:
        return get_procedure(procedure_id)
    except KeyError:
        raise HTTPException(404, "Procédure inconnue") from None


def _report(application: Application, today: date) -> ValidationReport:
    return validate(application, _procedure(application.procedure_id), today)


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/procedures")
def procedures() -> list[dict]:
    return [{"id": p["id"], "title": p["title"]} for p in load_procedures().values()]


@router.post("/applications", status_code=201)
def create_application(body: CreateApplication) -> Application:
    _procedure(body.procedure_id)
    return store.create(body.procedure_id)


@router.post("/applications/{application_id}/documents", status_code=201)
async def upload(
    application_id: str,
    file: UploadFile,
    document_type: str | None = Form(default=None),
) -> ExtractionResult:
    _application(application_id)
    forced_type: DocumentType | None = None
    if document_type:
        try:
            forced_type = DocumentType(document_type)
        except ValueError:
            raise HTTPException(400, "Type de document inconnu") from None
    filename = Path(file.filename or "document").name
    if Path(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(415, "Format non accepté")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Fichier trop volumineux")
    # OCR is slow and CPU bound. The raw file is never stored.
    result = await run_in_threadpool(analyze_document, filename, content, forced_type)
    with store.lock:  # reload: another upload may have finished meanwhile
        application = _application(application_id)
        _attach(application, result)
        store.save(application)
    return result


def _attach(application: Application, result: ExtractionResult) -> None:
    # A new document replaces the previous one of the same type.
    if result.document_type.value != "UNKNOWN":
        application.documents = [
            d for d in application.documents if d.document_type != result.document_type
        ]
    application.documents.append(result)
    application.approved_by = None  # any change needs a new human review


@router.get("/applications/{application_id}/report")
def report(application_id: str, today: date = Depends(get_today)) -> ValidationReport:
    return _report(_application(application_id), today)


@router.patch("/applications/{application_id}/documents/{document_id}/fields")
def update_document_fields(
    application_id: str,
    document_id: str,
    body: UpdateDocumentFields,
    today: date = Depends(get_today),
) -> DocumentFieldsUpdateResponse:
    with store.lock:
        application = _application(application_id)
        document = next((d for d in application.documents if d.document_id == document_id), None)
        if document is None:
            raise HTTPException(404, "Document introuvable")
        for name, raw_value in body.fields.items():
            value = raw_value.strip()
            if not value:
                document.fields.pop(name, None)
                continue
            existing = document.fields.get(name)
            document.fields[name] = ExtractedField(
                value=value,
                confidence=1.0,
                page=existing.page if existing else 1,
                box=existing.box if existing else None,
                needs_verification=False,
            )
        application.approved_by = None
        store.save(application)
        return DocumentFieldsUpdateResponse(document=document, report=_report(application, today))


@router.post("/applications/{application_id}/approve")
def approve(
    application_id: str, body: Approval, today: date = Depends(get_today)
) -> ValidationReport:
    with store.lock:
        application = _application(application_id)
        if _report(application, today).status == Status.INCOMPLETE:
            raise HTTPException(409, "Dossier incomplet : validation impossible")
        application.approved_by = body.reviewer
        store.save(application)
        return _report(application, today)


@router.get("/applications/{application_id}/export")
def export(application_id: str, format: str = "json", today: date = Depends(get_today)):
    application = _application(application_id)
    result = _report(application, today)
    if format == "json":
        return result
    if format != "pdf":
        raise HTTPException(400, "Format : json ou pdf")
    title = _procedure(application.procedure_id)["title"]
    return Response(
        to_pdf(result, title),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="dossier.pdf"'},
    )


@router.delete("/applications/{application_id}", status_code=204)
def delete(application_id: str) -> None:
    store.delete(application_id)


@router.post("/chat")
def chat(body: ChatRequest, today: date = Depends(get_today)) -> ChatResponse:
    _procedure(body.procedure_id)
    current = None
    if body.application_id:
        application = _application(body.application_id)
        if application.procedure_id != body.procedure_id:
            raise HTTPException(400, "Le dossier ne correspond pas à la procédure")
        current = _report(application, today)
    return assistant.answer(body.procedure_id, body.question, current)


@router.post("/chat/stream")
def chat_stream(body: ChatRequest, today: date = Depends(get_today)):
    _procedure(body.procedure_id)
    current = None
    if body.application_id:
        application = _application(body.application_id)
        if application.procedure_id != body.procedure_id:
            raise HTTPException(400, "Le dossier ne correspond pas à la procédure")
        current = _report(application, today)
    return StreamingResponse(
        assistant.stream_answer(body.procedure_id, body.question, current),
        media_type="application/x-ndjson",
    )
