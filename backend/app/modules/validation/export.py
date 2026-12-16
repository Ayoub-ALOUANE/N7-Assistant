"""PDF export. Owner: student 3."""
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.contracts import ValidationReport


def to_pdf(report: ValidationReport, title: str) -> bytes:
    styles = getSampleStyleSheet()
    buffer = BytesIO()

    def line(text: str, style: str = "BodyText") -> Paragraph:
        return Paragraph(escape(text), styles[style])

    story = [line(title, "Title"), line(f"Statut : {report.status.value}")]
    if report.approved_by:
        story.append(line(f"Validé par : {report.approved_by}"))
    story += [Spacer(1, 12), line("Checklist", "Heading2")]
    story += [line(f"{'[x]' if i.provided else '[ ]'} {i.label}") for i in report.checklist]
    story.append(line("Formulaire prérempli", "Heading2"))
    story += [line(f"{k} : {v or '(à compléter)'}") for k, v in report.form.items()]
    story.append(line("Anomalies", "Heading2"))
    story += [line(f"- {i.message}") for i in report.issues] or [line("Aucune.")]
    story += [Spacer(1, 24), line("Document fictif à usage académique.", "Italic")]
    SimpleDocTemplate(buffer).build(story)
    return buffer.getvalue()
