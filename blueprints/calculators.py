import math

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from common import commit_changes
from extensions import db
from models import AttendanceRecord

bp = Blueprint("calculators", __name__, url_prefix="/calculators")


def compute_attendance_metrics(attended, total, target_pct=75):
    attended = max(0, int(attended or 0))
    total = max(attended, int(total or 0))
    target = max(1, min(99, int(target_pct or 75)))
    pct = round((attended / total) * 100, 1) if total > 0 else 0.0
    ratio = target / 100.0

    if total == 0:
        status = "neutral"
        advice = "Mark your first class to start tracking."
        bunkable = 0
        needed = 0
    elif pct >= target:
        status = "safe"
        bunkable = max(0, math.floor((attended / ratio) - total))
        needed = 0
        advice = (
            f"Safe! You can skip up to {bunkable} class{'es' if bunkable != 1 else ''} and stay ≥ {target}%."
            if bunkable > 0
            else f"Right on the edge of {target}% — don't miss the next class!"
        )
    else:
        status = "danger"
        bunkable = 0
        needed = max(1, math.ceil((ratio * total - attended) / (1.0 - ratio)))
        advice = f"Attend next {needed} class{'es' if needed != 1 else ''} straight to reach {target}%."

    return {
        "pct": pct,
        "status": status,
        "bunkable": bunkable,
        "needed": needed,
        "advice": advice,
    }


@bp.get("/")
@login_required
def index():
    records = (
        AttendanceRecord.query.filter_by(user_id=current_user.id)
        .order_by(AttendanceRecord.updated_at.desc())
        .all()
    )
    enriched = []
    total_att = 0
    total_cls = 0
    for rec in records:
        total_att += rec.attended_classes
        total_cls += rec.total_classes
        enriched.append({
            "rec": rec,
            **compute_attendance_metrics(rec.attended_classes, rec.total_classes, rec.target_percent),
        })
    overall_pct = round((total_att / total_cls) * 100, 1) if total_cls else 0.0

    return render_template(
        "calculators.html",
        attendance_items=enriched,
        overall_pct=overall_pct,
        total_att=total_att,
        total_cls=total_cls,
    )


@bp.post("/attendance/add")
@login_required
def add_attendance():
    subject_name = (request.form.get("subject_name") or "").strip()[:120]
    try:
        attended = max(0, int(request.form.get("attended_classes") or 0))
        total = max(0, int(request.form.get("total_classes") or 0))
        target = max(50, min(95, int(request.form.get("target_percent") or 75)))
    except ValueError:
        flash("Enter valid class counts.", "error")
        return redirect(url_for("calculators.index"))

    if len(subject_name) < 2:
        flash("Enter a subject name (at least 2 characters).", "error")
        return redirect(url_for("calculators.index"))
    if attended > total:
        flash("Attended classes cannot exceed total classes held.", "error")
        return redirect(url_for("calculators.index"))

    db.session.add(AttendanceRecord(
        user_id=current_user.id,
        subject_name=subject_name,
        attended_classes=attended,
        total_classes=total,
        target_percent=target,
    ))
    commit_changes()
    flash(f"Attendance tracker added for {subject_name}.", "success")
    return redirect(url_for("calculators.index"))


@bp.post("/attendance/<int:rec_id>/mark")
@login_required
def mark_attendance(rec_id):
    rec = AttendanceRecord.query.filter_by(id=rec_id, user_id=current_user.id).first_or_404()
    action = (request.form.get("action") or "present").strip().lower()
    rec.total_classes += 1
    if action == "present":
        rec.attended_classes += 1
    commit_changes()
    label = "Present (+1)" if action == "present" else "Absent (+1)"
    flash(f"{rec.subject_name}: Marked {label}.", "success")
    return redirect(url_for("calculators.index"))


@bp.post("/attendance/<int:rec_id>/delete")
@login_required
def delete_attendance(rec_id):
    rec = AttendanceRecord.query.filter_by(id=rec_id, user_id=current_user.id).first_or_404()
    db.session.delete(rec)
    commit_changes()
    flash("Attendance tracker removed.", "success")
    return redirect(url_for("calculators.index"))
