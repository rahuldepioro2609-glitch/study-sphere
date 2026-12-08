from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, flash, jsonify, render_template, request
from flask_login import current_user, login_required

from common import commit_changes, owned_subject, parse_int, require_csrf
from extensions import db
from models import FocusSession, Subject

bp = Blueprint("focus", __name__, url_prefix="/focus")
MODES = {"Pomodoro", "Deep Focus", "Custom"}


@bp.get("/")
@login_required
def index():
    sessions = FocusSession.query.filter_by(user_id=current_user.id).order_by(
        FocusSession.completed_at.desc()
    ).all()
    today = date.today()
    today_minutes = sum(
        item.duration_minutes for item in sessions
        if item.completed and item.completed_at.date() == today
    )
    total_minutes = sum(
        item.duration_minutes for item in FocusSession.query.filter_by(
            user_id=current_user.id, completed=True
        ).all()
    )
    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name).all()
    return render_template(
        "focus.html", sessions=sessions, subjects=subjects, today_minutes=today_minutes,
        total_minutes=total_minutes, forest_count=FocusSession.query.filter_by(
            user_id=current_user.id, completed=True
        ).count(),
    )


@bp.post("/complete")
@login_required
def complete():
    require_csrf()
    mode = request.form.get("mode", "")
    if mode not in MODES:
        return jsonify(error="Choose a valid focus mode."), 400
    try:
        minutes = parse_int(request.form.get("duration_minutes"), "Duration", 1, 240)
        if mode == "Pomodoro" and minutes != 25:
            raise ValueError("Pomodoro sessions must be 25 minutes.")
        if mode == "Deep Focus" and minutes != 50:
            raise ValueError("Deep Focus sessions must be 50 minutes.")
        subject_id = request.form.get("subject_id", type=int)
        subject = owned_subject(subject_id) if subject_id else None
        session_item = FocusSession(
            user_id=current_user.id, subject_id=subject.id if subject else None,
            mode=mode, duration_minutes=minutes,
            tree_stage=min(4, max(1, minutes // 10)), completed=True,
        )
        db.session.add(session_item)
        today = date.today()
        if current_user.last_active_date != today:
            current_user.streak_count = (
                current_user.streak_count + 1
                if current_user.last_active_date == today - timedelta(days=1) else 1
            )
            current_user.last_active_date = today
        commit_changes()
        return jsonify(
            success=True,
            focus_today=sum(
                item.duration_minutes for item in FocusSession.query.filter_by(
                    user_id=current_user.id, completed=True
                ).all() if item.completed_at.date() == today
            ),
            streak=current_user.streak_count,
            forest_count=FocusSession.query.filter_by(user_id=current_user.id, completed=True).count(),
        )
    except ValueError as exc:
        db.session.rollback()
        return jsonify(error=str(exc)), 400
