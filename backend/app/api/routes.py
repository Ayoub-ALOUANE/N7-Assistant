from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.auth import User, get_current_user, require_student, require_validator
from app.config import ALLOWED_EXTENSIONS, MAX_UPLOAD_BYTES
from app.demo_store import demo_manager
from app.contracts import (
    Application,
    ApplicationView,
    Approval,
    BlockDecision,
    ChatRequest,
    ChatResponse,
    CreateApplication,
    DocumentFieldsUpdateResponse,
    DocumentType,
    ExtractedField,
    ExtractionResult,
    Status,
    UpdateApplication,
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


def _active_store(user: User):
    if user.is_demo and user.demo_sid:
        return demo_manager.for_session(user.demo_sid)
    return store


def _can_access(user: User, application: Application) -> bool:
    if user.role == "validator":
        return True
    return application.owner == user.username


def _application(application_id: str, user: User) -> Application:
    application = _active_store(user).get(application_id)
    if not application or not _can_access(user, application):
        raise HTTPException(404, "Dossier introuvable")
    return application


def _procedure(procedure_id: str) -> dict:
    try:
        return get_procedure(procedure_id)
    except KeyError:
        raise HTTPException(404, "Procédure inconnue") from None


def _report(application: Application, today: date) -> ValidationReport:
    return validate(application, _procedure(application.procedure_id), today)


def _modification_lock_message(report: ValidationReport) -> str | None:
    if report.approved_by or report.status == Status.APPROVED:
        return "Dossier validé : modification impossible"
    # Only a manual validator block locks the dossier. Automatic blocks caused
    # by inconsistent or expired documents stay editable so the student can fix them.
    if report.blocked_reason:
        return f"Dossier bloqué par le validateur : {report.blocked_reason}"
    return None


def _ensure_editable(application: Application, user: User, today: date) -> None:
    if user.role != "student":
        return
    message = _modification_lock_message(_report(application, today))
    if message:
        raise HTTPException(409, message)


def _view(application: Application, today: date) -> ApplicationView:
    return ApplicationView(**application.model_dump(), status=_report(application, today).status)


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/procedures")
def procedures(user: User = Depends(get_current_user)) -> list[dict]:
    return [{"id": p["id"], "title": p["title"]} for p in load_procedures().values()]


@router.post("/applications", status_code=201)
def create_application(
    body: CreateApplication,
    user: User = Depends(require_student),
    today: date = Depends(get_today),
) -> ApplicationView:
    _procedure(body.procedure_id)
    active = _active_store(user)
    with active.lock:
        if user.role == "student" and active.get_by_owner_procedure(user.username, body.procedure_id) is not None:
            raise HTTPException(409, "Vous avez déjà un dossier pour cette démarche.")
        return _view(active.create(body.procedure_id, owner=user.username), today)


@router.get("/applications")
def list_applications(
    user: User = Depends(get_current_user),
    today: date = Depends(get_today),
) -> list[ApplicationView]:
    return [
        _view(application, today)
        for application in _active_store(user).list()
        if _can_access(user, application)
    ]


@router.get("/applications/{application_id}")
def get_application(
    application_id: str,
    user: User = Depends(get_current_user),
    today: date = Depends(get_today),
) -> ApplicationView:
    return _view(_application(application_id, user), today)


@router.patch("/applications/{application_id}")
def update_application(
    application_id: str,
    body: UpdateApplication,
    user: User = Depends(get_current_user),
    today: date = Depends(get_today),
) -> ApplicationView:
    active = _active_store(user)
    with active.lock:
        application = _application(application_id, user)
        _ensure_editable(application, user, today)
        allowed = set(_procedure(application.procedure_id)["form_fields"])
        if set(body.form_overrides) - allowed:
            raise HTTPException(422, "Champ de formulaire inconnu")
        previous = application.form_overrides.copy()
        for name, value in body.form_overrides.items():
            if value is None:
                application.form_overrides.pop(name, None)
            else:
                application.form_overrides[name] = value.strip()
        if previous != application.form_overrides:
            application.approved_by = None
            active.save(application)
        return _view(application, today)


@router.delete("/applications/{application_id}/documents/{document_id}", status_code=204)
def delete_document(
    application_id: str,
    document_id: str,
    user: User = Depends(get_current_user),
    today: date = Depends(get_today),
) -> None:
    active = _active_store(user)
    with active.lock:
        application = _application(application_id, user)
        _ensure_editable(application, user, today)
        remaining = [d for d in application.documents if d.document_id != document_id]
        if len(remaining) == len(application.documents):
            raise HTTPException(404, "Document introuvable")
        application.documents = remaining
        application.approved_by = None
        active.save(application)
        active.delete_file(document_id)


def _media_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    return {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".txt": "text/plain; charset=utf-8",
    }.get(ext, "application/octet-stream")


@router.post("/applications/{application_id}/documents", status_code=201)
async def upload(
    application_id: str,
    file: UploadFile,
    document_type: str | None = Form(default=None),
    user: User = Depends(get_current_user),
    today: date = Depends(get_today),
) -> ExtractionResult:
    application = _application(application_id, user)
    _ensure_editable(application, user, today)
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
    result = await run_in_threadpool(analyze_document, filename, content, forced_type)
    active = _active_store(user)
    with active.lock:  # reload: another upload may have finished meanwhile
        application = _application(application_id, user)
        _ensure_editable(application, user, today)
        _attach(application, result, active)
        active.save(application)
        active.save_file(application_id, result.document_id, filename, _media_type(filename), content)
    return result


def _attach(application: Application, result: ExtractionResult, active=store) -> None:
    # A new document replaces the previous one of the same type.
    if result.document_type.value != "UNKNOWN":
        for existing in application.documents:
            if existing.document_type == result.document_type:
                active.delete_file(existing.document_id)
        application.documents = [
            d for d in application.documents if d.document_type != result.document_type
        ]
    application.documents.append(result)
    application.approved_by = None  # any change needs a new human review


@router.get("/applications/{application_id}/documents/{document_id}/file")
def get_document_file(
    application_id: str,
    document_id: str,
    user: User = Depends(get_current_user),
):
    application = _application(application_id, user)
    if not any(d.document_id == document_id for d in application.documents):
        raise HTTPException(404, "Document introuvable")
    stored = _active_store(user).get_file(application_id, document_id)
    if not stored:
        raise HTTPException(404, "Fichier original non disponible")
    filename, media_type, content = stored
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'inline; filename="{Path(filename).name}"'},
    )


@router.get("/applications/{application_id}/report")
def report(
    application_id: str,
    user: User = Depends(get_current_user),
    today: date = Depends(get_today),
) -> ValidationReport:
    return _report(_application(application_id, user), today)


@router.patch("/applications/{application_id}/documents/{document_id}/fields")
def update_document_fields(
    application_id: str,
    document_id: str,
    body: UpdateDocumentFields,
    user: User = Depends(get_current_user),
    today: date = Depends(get_today),
) -> DocumentFieldsUpdateResponse:
    active = _active_store(user)
    with active.lock:
        application = _application(application_id, user)
        _ensure_editable(application, user, today)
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
        active.save(application)
        return DocumentFieldsUpdateResponse(document=document, report=_report(application, today))


@router.post("/applications/{application_id}/approve")
def approve(
    application_id: str,
    body: Approval,
    user: User = Depends(require_validator),
    today: date = Depends(get_today),
) -> ValidationReport:
    with store.lock:
        application = _application(application_id, user)
        if _report(application, today).status in {Status.INCOMPLETE, Status.BLOCKED}:
            raise HTTPException(409, "Dossier incomplet ou bloqué : validation impossible")
        application.approved_by = user.display_name
        store.save(application)
        return _report(application, today)


@router.post("/applications/{application_id}/block")
def block(
    application_id: str,
    body: BlockDecision,
    user: User = Depends(require_validator),
    today: date = Depends(get_today),
) -> ValidationReport:
    if not body.reason.strip() or len(body.reason.strip()) < 3:
        raise HTTPException(422, "Motif de blocage requis")
    with store.lock:
        application = _application(application_id, user)
        application.blocked_by = user.display_name
        application.blocked_reason = body.reason.strip()
        application.approved_by = None
        store.save(application)
        return _report(application, today)


@router.post("/applications/{application_id}/reopen")
def reopen(
    application_id: str,
    user: User = Depends(require_validator),
    today: date = Depends(get_today),
) -> ValidationReport:
    with store.lock:
        application = _application(application_id, user)
        if not application.blocked_reason:
            raise HTTPException(409, "Aucun blocage manuel à lever")
        application.blocked_by = None
        application.blocked_reason = None
        store.save(application)
        return _report(application, today)


@router.get("/applications/{application_id}/export")
def export(
    application_id: str,
    format: str = "json",
    user: User = Depends(get_current_user),
    today: date = Depends(get_today),
):
    application = _application(application_id, user)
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
def delete(application_id: str, user: User = Depends(get_current_user)) -> None:
    _application(application_id, user)
    _active_store(user).delete(application_id)


@router.post("/chat")
def chat(
    body: ChatRequest,
    user: User = Depends(get_current_user),
    today: date = Depends(get_today),
) -> ChatResponse:
    _procedure(body.procedure_id)
    current = None
    if body.application_id:
        application = _application(body.application_id, user)
        if application.procedure_id != body.procedure_id:
            raise HTTPException(400, "Le dossier ne correspond pas à la procédure")
        current = _report(application, today)
    return assistant.answer(body.procedure_id, body.question, current)


@router.post("/chat/stream")
def chat_stream(
    body: ChatRequest,
    user: User = Depends(get_current_user),
    today: date = Depends(get_today),
):
    _procedure(body.procedure_id)
    current = None
    if body.application_id:
        application = _application(body.application_id, user)
        if application.procedure_id != body.procedure_id:
            raise HTTPException(400, "Le dossier ne correspond pas à la procédure")
        current = _report(application, today)
    return StreamingResponse(
        assistant.stream_answer(body.procedure_id, body.question, current),
        media_type="application/x-ndjson",
    )
