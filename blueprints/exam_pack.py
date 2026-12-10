from io import BytesIO
import json

from flask import Blueprint, flash, make_response, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from common import commit_changes
from extensions import db
from models import ExamPack, StickyNote, Subject
from services.ai_engine import extract_document_text, generate_exam_pack, get_assistant_profile
from services.subscription_service import check_and_consume_feature

bp = Blueprint("exam_pack", __name__, url_prefix="/exam-pack")


def _hydrate_pack(pack):
    try:
        cheat_sheet = json.loads(pack.cheat_sheet_json or "[]")
    except ValueError:
        cheat_sheet = []
    try:
        expected_questions = json.loads(pack.expected_questions_json or "[]")
    except ValueError:
        expected_questions = []
    try:
        mcqs = json.loads(pack.mcqs_json or "[]")
    except ValueError:
        mcqs = []
    return {
        "pack": pack,
        "cheat_sheet": cheat_sheet,
        "expected_questions": expected_questions,
        "mcqs": mcqs,
    }


@bp.get("/")
@login_required
def index():
    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name.asc()).all()
    packs = (
        ExamPack.query.filter_by(user_id=current_user.id)
        .order_by(ExamPack.created_at.desc())
        .limit(20)
        .all()
    )
    active_pack = _hydrate_pack(packs[0]) if packs else None
    return render_template(
        "exam_pack.html",
        subjects=subjects,
        packs=packs,
        active_pack=active_pack,
    )


@bp.get("/<int:pack_id>")
@login_required
def view_pack(pack_id):
    pack = ExamPack.query.filter_by(id=pack_id, user_id=current_user.id).first_or_404()
    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name.asc()).all()
    packs = (
        ExamPack.query.filter_by(user_id=current_user.id)
        .order_by(ExamPack.created_at.desc())
        .limit(20)
        .all()
    )
    return render_template(
        "exam_pack.html",
        subjects=subjects,
        packs=packs,
        active_pack=_hydrate_pack(pack),
    )


@bp.post("/generate")
@login_required
def generate():
    allowed, limit_msg, _status = check_and_consume_feature(
        current_user.id, "exam_pack", "AI Exam Pack (PDF/PYQ)"
    )
    if not allowed:
        flash(limit_msg, "error")
        return redirect(url_for("exam_pack.index", upgrade=1))

    title = (request.form.get("title") or "").strip()[:160]
    doc_type = (request.form.get("doc_type") or "Notes").strip()
    if doc_type not in ("Notes", "PYQ"):
        doc_type = "Notes"

    subject_id_raw = (request.form.get("subject_id") or "").strip()
    subject = None
    if subject_id_raw.isdigit():
        subject = Subject.query.filter_by(id=int(subject_id_raw), user_id=current_user.id).first()

    pasted_text = (request.form.get("source_text") or "").strip()
    uploaded_file = request.files.get("document_file")
    extracted_text, filename = extract_document_text(uploaded_file)

    combined_text = "\n\n".join(part for part in (extracted_text, pasted_text) if part).strip()
    if len(combined_text) < 20:
        if filename and not extracted_text:
            flash(
                "Could not read text from this PDF (it may be scanned images). Paste key notes/questions below instead.",
                "error",
            )
        else:
            flash("Upload a PDF/TXT notes file or paste at least 20 characters of notes/PYQ text.", "error")
        return redirect(url_for("exam_pack.index"))

    if not title:
        title = (filename.rsplit(".", 1)[0] if filename else "") or (
            f"{subject.name} {doc_type} Pack" if subject else f"Exam {doc_type} Pack"
        )
        title = title[:160]

    assistant_key = getattr(current_user, "preferred_assistant", "depali")
    mentor = get_assistant_profile(assistant_key)
    pack_data, ai_source = generate_exam_pack(
        title=title,
        raw_text=combined_text,
        doc_type=doc_type,
        subject_name=subject.name if subject else "",
        assistant_key=assistant_key,
    )

    pack = ExamPack(
        user_id=current_user.id,
        subject_id=subject.id if subject else None,
        title=title,
        doc_type=doc_type,
        source_filename=filename,
        cheat_sheet_json=json.dumps(pack_data["cheat_sheet"]),
        expected_questions_json=json.dumps(pack_data["expected_questions"]),
        mcqs_json=json.dumps(pack_data["mcqs"]),
        study_tip=pack_data["study_tip"],
        ai_source=ai_source,
        mentor_name=mentor["name"],
    )
    db.session.add(pack)
    commit_changes()
    flash(f"{mentor['name']} generated your AI Exam Pack ({ai_source})!", "success")
    return redirect(url_for("exam_pack.view_pack", pack_id=pack.id))


@bp.post("/<int:pack_id>/save-note")
@login_required
def save_to_notes(pack_id):
    pack = ExamPack.query.filter_by(id=pack_id, user_id=current_user.id).first_or_404()
    hydrated = _hydrate_pack(pack)
    bullets = "\n".join(f"• {line}" for line in hydrated["cheat_sheet"][:10])
    note = StickyNote(
        user_id=current_user.id,
        title=f"Cheat Sheet: {pack.title}"[:120],
        content=bullets or pack.study_tip or pack.title,
        color="#ede9fe",
    )
    db.session.add(note)
    commit_changes()
    flash("Cheat sheet saved to your Notes & To-Do board!", "success")
    return redirect(url_for("exam_pack.view_pack", pack_id=pack.id))


@bp.get("/<int:pack_id>/pdf")
@login_required
def download_pdf(pack_id):
    pack = ExamPack.query.filter_by(id=pack_id, user_id=current_user.id).first_or_404()
    hydrated = _hydrate_pack(pack)

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter,
        rightMargin=0.65 * inch, leftMargin=0.65 * inch,
        topMargin=0.65 * inch, bottomMargin=0.65 * inch,
        title=f"StudySphere Exam Pack - {pack.title}",
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"StudySphere AI Exam Pack · {pack.doc_type}", styles["Title"]),
        Paragraph(f"<b>{pack.title}</b> · Prepared by {pack.mentor_name} AI ({pack.ai_source})", styles["Normal"]),
        Spacer(1, 12),
        Paragraph("<b>1-Page High-Yield Cheat Sheet</b>", styles["Heading2"]),
    ]
    for pt in hydrated["cheat_sheet"]:
        story.append(Paragraph(f"• {pt}", styles["Normal"]))
        story.append(Spacer(1, 4))

    story.append(Spacer(1, 10))
    story.append(Paragraph("<b>Expected Exam Questions & Model Answers</b>", styles["Heading2"]))
    for idx, eq in enumerate(hydrated["expected_questions"], start=1):
        story.append(Paragraph(f"<b>Q{idx} [{eq.get('marks', '5M')}]:</b> {eq.get('q', '')}", styles["Normal"]))
        story.append(Paragraph(f"<i>Answer:</i> {eq.get('answer', '')}", styles["Normal"]))
        story.append(Spacer(1, 6))

    if pack.study_tip:
        story.append(Spacer(1, 8))
        story.append(Paragraph(f"<b>Mentor Tip:</b> {pack.study_tip}", styles["Normal"]))

    doc.build(story)
    resp = make_response(buffer.getvalue())
    resp.headers["Content-Type"] = "application/pdf"
    resp.headers["Content-Disposition"] = f'attachment; filename="studysphere-exam-pack-{pack.id}.pdf"'
    return resp


@bp.post("/<int:pack_id>/delete")
@login_required
def delete_pack(pack_id):
    pack = ExamPack.query.filter_by(id=pack_id, user_id=current_user.id).first_or_404()
    db.session.delete(pack)
    commit_changes()
    flash("Exam pack deleted.", "success")
    return redirect(url_for("exam_pack.index"))
