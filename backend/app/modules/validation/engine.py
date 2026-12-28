"""Deterministic rules. Owner: student 3. The LLM never decides completeness."""
from datetime import date

from app.config import CONFIDENCE_THRESHOLD
from app.contracts import (
    Application,
    ChecklistItem,
    DocumentType,
    Issue,
    Severity,
    Status,
    ValidationReport,
)
from app.text import normalize

IDENTITY_FIELDS = ("nom", "prenom")


def validate(application: Application, procedure: dict, today: date) -> ValidationReport:
    issues: list[Issue] = []
    checklist: list[ChecklistItem] = []
    documents = {d.document_type: d for d in application.documents}

    for rule in procedure["documents"]:
        doc_type = DocumentType(rule["type"])
        document = documents.get(doc_type)
        checklist.append(
            ChecklistItem(document_type=doc_type, label=rule["label"], provided=bool(document))
        )
        if not document:
            issues.append(Issue(
                code="MISSING_DOCUMENT", severity=Severity.ERROR, document_type=doc_type,
                message=f"Pièce manquante : {rule['label']}.",
            ))
            continue
        for name in rule.get("required_fields", []):
            if name not in document.fields:
                issues.append(Issue(
                    code="MISSING_FIELD", severity=Severity.ERROR, document_type=doc_type,
                    field=name, message=f"Champ « {name} » introuvable dans : {rule['label']}.",
                ))
        for name, field in document.fields.items():
            if field.needs_verification or field.confidence < CONFIDENCE_THRESHOLD:
                issues.append(Issue(
                    code="LOW_CONFIDENCE", severity=Severity.WARNING, document_type=doc_type,
                    field=name, message=f"Champ « {name} » à vérifier.",
                ))
        if "max_age_days" in rule and "date_emission" in document.fields:
            issues.extend(_check_age(rule, doc_type, document.fields["date_emission"].value, today))

    for document in application.documents:
        if document.document_type == DocumentType.UNKNOWN:
            issues.append(Issue(
                code="UNKNOWN_DOCUMENT", severity=Severity.WARNING,
                message=f"Document non reconnu ({document.filename}) : vérifiez qu'il s'agit bien d'une pièce demandée.",
            ))
        for warning in document.warnings:
            issues.append(Issue(
                code="BLURRY_OR_UNREADABLE",
                severity=Severity.WARNING,
                document_type=document.document_type,
                message=f"{document.filename} : {warning}",
            ))

    issues.extend(_check_consistency(application))
    seen: set[tuple[str, DocumentType | None, str | None, str]] = set()
    unique_issues: list[Issue] = []
    for issue in issues:
        key = (issue.code, issue.document_type, issue.field, issue.message)
        if key not in seen:
            seen.add(key)
            unique_issues.append(issue)
    issues = unique_issues

    blocking = any(i.severity == Severity.ERROR for i in issues)
    if blocking:
        status = Status.INCOMPLETE
    elif application.approved_by:
        status = Status.APPROVED
    else:
        status = Status.READY_FOR_REVIEW
    return ValidationReport(
        application_id=application.id,
        procedure_id=application.procedure_id,
        status=status,
        checklist=checklist,
        issues=issues,
        form=_prefill(application, procedure),
        approved_by=application.approved_by,
    )


def _check_age(rule: dict, doc_type: DocumentType, raw: str, today: date) -> list[Issue]:
    try:
        issued = date.fromisoformat(raw)
    except ValueError:
        return [Issue(
            code="INVALID_DATE", severity=Severity.WARNING, document_type=doc_type,
            field="date_emission", message=f"Date illisible : {raw} (format AAAA-MM-JJ).",
        )]
    age = (today - issued).days
    if 0 <= age <= rule["max_age_days"]:
        return []
    return [Issue(
        code="EXPIRED_DOCUMENT", severity=Severity.ERROR, document_type=doc_type,
        field="date_emission",
        message=f"{rule['label']} : date non valide ({raw}), "
                f"moins de {rule['max_age_days']} jours exigés.",
    )]


def _check_consistency(application: Application) -> list[Issue]:
    issues = []
    for name in IDENTITY_FIELDS:
        values = {
            normalize(d.fields[name].value): d.fields[name].value
            for d in application.documents
            if name in d.fields
        }
        if len(values) > 1:
            issues.append(Issue(
                code="INCONSISTENT_FIELD", severity=Severity.WARNING, field=name,
                message=f"Valeurs différentes pour « {name} » : {', '.join(values.values())}.",
            ))
    return issues


def _prefill(application: Application, procedure: dict) -> dict[str, str]:
    form = {name: "" for name in procedure["form_fields"]}
    for document in application.documents:
        for name, field in document.fields.items():
            if name in form and not form[name]:
                form[name] = field.value
    return form
