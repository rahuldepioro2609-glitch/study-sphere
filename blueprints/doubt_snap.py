import base64
import json

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from extensions import db
from models import DoubtSnap, StickyNote, Subject
from services.ai_engine import get_assistant_profile, solve_doubt_snap
from services.subscription_service import check_and_consume_feature

bp = Blueprint("doubt_snap", __name__, url_prefix="/doubt-snap")

ALLOWED_IMAGE_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "image/gif",
}
MAX_IMAGE_BYTES = 4 * 1024 * 1024  # 4 MB


def _serialize_snap(snap):
    try:
        steps = json.loads(snap.solution_steps_json or "[]")
    except (TypeError, ValueError):
        steps = []
    return {
        "snap": snap,
        "steps": steps if isinstance(steps, list) else [],
    }


@bp.get("/")
@login_required
def index():
    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name).all()
    snaps = (
        DoubtSnap.query.filter_by(user_id=current_user.id)
        .order_by(DoubtSnap.created_at.desc())
        .limit(20)
        .all()
    )
    active_snap = _serialize_snap(snaps[0]) if snaps else None
    return render_template(
        "doubt_snap.html",
        subjects=subjects,
        snaps=snaps,
        active_snap=active_snap,
    )


@bp.get("/<int:snap_id>")
@login_required
def view_snap(snap_id):
    snap = DoubtSnap.query.filter_by(id=snap_id, user_id=current_user.id).first_or_404()
    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name).all()
    snaps = (
        DoubtSnap.query.filter_by(user_id=current_user.id)
        .order_by(DoubtSnap.created_at.desc())
        .limit(20)
        .all()
    )
    return render_template(
        "doubt_snap.html",
        subjects=subjects,
        snaps=snaps,
        active_snap=_serialize_snap(snap),
    )


@bp.post("/solve")
@login_required
def solve():
    subject_id = request.form.get("subject_id", type=int)
    question_note = (request.form.get("question_note") or "").strip()[:1000]
    upload = request.files.get("doubt_image")

    image_b64 = ""
    mime_type = ""
    image_data_uri = ""

    if upload and upload.filename:
        mime_type = (upload.mimetype or "").lower()
        if mime_type == "image/jpg":
            mime_type = "image/jpeg"
        if mime_type not in ALLOWED_IMAGE_TYPES:
            flash("Please upload a PNG, JPG, WEBP, or GIF image.", "error")
            return redirect(url_for("doubt_snap.index"))
        raw = upload.read(MAX_IMAGE_BYTES + 1)
        if len(raw) > MAX_IMAGE_BYTES:
            flash("Image must be under 4 MB.", "error")
            return redirect(url_for("doubt_snap.index"))
        if raw:
            image_b64 = base64.b64encode(raw).decode("ascii")
            image_data_uri = f"data:{mime_type};base64,{image_b64}"

    if not image_b64 and not question_note:
        flash("Upload a question photo or type your doubt to solve.", "error")
        return redirect(url_for("doubt_snap.index"))

    allowed, msg, _ = check_and_consume_feature(current_user.id, "doubt_snap")
    if not allowed:
        flash(msg, "error")
        return redirect(url_for("doubt_snap.index", upgrade="1"))

    subject = (
        Subject.query.filter_by(id=subject_id, user_id=current_user.id).first()
        if subject_id
        else None
    )
    mentor_key = getattr(current_user, "preferred_assistant", "depali")
    mentor = get_assistant_profile(mentor_key)

    result, ai_source = solve_doubt_snap(
        image_b64=image_b64,
        mime_type=mime_type or "image/jpeg",
        question_note=question_note,
        subject_name=subject.name if subject else "",
        assistant_key=mentor_key,
    )

    snap = DoubtSnap(
        user_id=current_user.id,
        subject_id=subject.id if subject else None,
        question_title=result["title"][:160],
        question_note=question_note,
        image_data=image_data_uri,
        detected_topic=result["detected_topic"][:120],
        solution_steps_json=json.dumps(result["steps"]),
        final_answer=result["final_answer"],
        concept_trick=result["concept_trick"],
        ai_source=ai_source[:50],
        mentor_name=mentor["name"],
    )
    db.session.add(snap)
    db.session.commit()
    flash(f"Solved by {mentor['name']} AI! Review your step-by-step solution below.", "success")
    return redirect(url_for("doubt_snap.view_snap", snap_id=snap.id))


@bp.post("/<int:snap_id>/save-note")
@login_required
def save_to_notes(snap_id):
    snap = DoubtSnap.query.filter_by(id=snap_id, user_id=current_user.id).first_or_404()
    data = _serialize_snap(snap)
    lines = [f"Topic: {snap.detected_topic}"]
    for idx, step in enumerate(data["steps"], start=1):
        lines.append(f"{idx}. {step}")
    lines.append(f"\nFinal Answer: {snap.final_answer}")
    if snap.concept_trick:
        lines.append(f"Trick: {snap.concept_trick}")

    note = StickyNote(
        user_id=current_user.id,
        title=f"Doubt: {snap.question_title}"[:120],
        content="\n".join(lines)[:4000],
        color="#dcfce7",
    )
    db.session.add(note)
    db.session.commit()
    flash("Solution saved to your Sticky Notes!", "success")
    return redirect(url_for("doubt_snap.view_snap", snap_id=snap.id))


@bp.post("/<int:snap_id>/delete")
@login_required
def delete_snap(snap_id):
    snap = DoubtSnap.query.filter_by(id=snap_id, user_id=current_user.id).first_or_404()
    db.session.delete(snap)
    db.session.commit()
    flash("Doubt snap removed.", "success")
    return redirect(url_for("doubt_snap.index"))
