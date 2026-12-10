from datetime import datetime, timezone
import json
import re

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from common import (
    commit_changes, owned_subject, owned_topic, parse_date, parse_float, require_csrf,
)
from extensions import db
from models import Subject, SyllabusDocument, Topic
from services.ai_engine import parse_syllabus_text

bp = Blueprint("syllabus", __name__, url_prefix="/syllabus")
STATUSES = {"Pending", "In Progress", "Completed"}


@bp.get("/")
@login_required
def index():
    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name).all()
    status = request.args.get("status", "All")
    topics_query = Topic.query.filter_by(user_id=current_user.id)
    if status in STATUSES:
        topics_query = topics_query.filter_by(status=status)
    elif status != "All":
        status = "All"
    topics = topics_query.order_by(Topic.unit_name.asc(), Topic.chapter_name.asc(), Topic.deadline.asc(), Topic.title.asc()).all()
    total = Topic.query.filter_by(user_id=current_user.id).count()
    complete = Topic.query.filter_by(user_id=current_user.id, status="Completed").count()
    return render_template(
        "syllabus.html", subjects=subjects, topics=topics, status=status,
        total=total, complete=complete,
    )


@bp.post("/subjects/add")
@login_required
def add_subject():
    require_csrf()
    from services.subscription_service import FREE_MAX_SUBJECTS, get_user_subscription_state
    sub_state = get_user_subscription_state(current_user.id)
    if not sub_state["is_premium"]:
        current_count = Subject.query.filter_by(user_id=current_user.id).count()
        if current_count >= FREE_MAX_SUBJECTS:
            flash(
                f"Free plan supports up to {FREE_MAX_SUBJECTS} subjects. Upgrade to StudySphere Pro for unlimited subjects.",
                "error",
            )
            return redirect(url_for("syllabus.index", upgrade="1"))

    name = request.form.get("name", "").strip()
    code = request.form.get("code", "").strip()
    color = request.form.get("color", "#6366f1")
    try:
        target = parse_float(request.form.get("target_percentage", 75), "Target percentage", 0, 100)
        if not name or len(name) > 120 or len(code) > 30:
            raise ValueError("Enter a subject name and a code of up to 30 characters.")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("Choose a valid subject color.")
        db.session.add(Subject(
            user_id=current_user.id, name=name, code=code, color=color, target_percentage=target
        ))
        commit_changes()
        flash("Subject added.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("syllabus.index"))


@bp.post("/subjects/<int:subject_id>/edit")
@login_required
def edit_subject(subject_id):
    require_csrf()
    subject = owned_subject(subject_id)
    try:
        name = request.form.get("name", "").strip()
        color = request.form.get("color", "#6366f1")
        if not name or len(name) > 120 or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("Enter a valid subject name and color.")
        subject.name = name
        subject.code = request.form.get("code", "").strip()[:30]
        subject.color = color
        subject.target_percentage = parse_float(request.form.get("target_percentage", 75), "Target percentage", 0, 100)
        commit_changes()
        flash("Subject updated.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("syllabus.index"))


@bp.post("/subjects/<int:subject_id>/delete")
@login_required
def delete_subject(subject_id):
    require_csrf()
    db.session.delete(owned_subject(subject_id))
    commit_changes()
    flash("Subject and its syllabus topics/results were deleted.", "success")
    return redirect(url_for("syllabus.index"))


@bp.post("/import")
@login_required
def import_syllabus():
    from services.subscription_service import check_and_consume_feature

    require_csrf()
    try:
        subject = owned_subject(request.form.get("subject_id", type=int))
        raw_text = request.form.get("syllabus_text", "").strip()
        uploaded = request.files.get("syllabus_file")
        if uploaded and uploaded.filename:
            file_text = uploaded.read().decode("utf-8", errors="ignore").strip()
            if file_text:
                raw_text = f"{raw_text}\n{file_text}".strip() if raw_text else file_text
        if not raw_text:
            raise ValueError("Paste your syllabus text or upload a text/markdown file.")

        allowed, limit_msg, _ = check_and_consume_feature(
            current_user.id, "syllabus_import", "Smart Syllabus AI Import"
        )
        if not allowed:
            flash(limit_msg, "error")
            return redirect(url_for("syllabus.index", upgrade="1"))

        units, source = parse_syllabus_text(subject.name, raw_text)
        existing_titles = {
            t.title.strip().lower()
            for t in Topic.query.filter_by(user_id=current_user.id, subject_id=subject.id).all()
        }
        added_count = 0
        for block in units:
            unit_name = block["unit"][:120]
            chapter_name = block["chapter"][:120]
            for topic_title in block["topics"]:
                clean_title = topic_title.strip()[:160]
                if clean_title and clean_title.lower() not in existing_titles:
                    db.session.add(Topic(
                        user_id=current_user.id,
                        subject_id=subject.id,
                        unit_name=unit_name,
                        chapter_name=chapter_name,
                        title=clean_title,
                        status="Pending",
                    ))
                    existing_titles.add(clean_title.lower())
                    added_count += 1

        db.session.add(SyllabusDocument(
            user_id=current_user.id,
            subject_id=subject.id,
            raw_text=raw_text[:20000],
            parsed_units_json=json.dumps(units),
            source=source,
        ))
        commit_changes()
        flash(f"Syllabus imported via {source}: {added_count} new topic(s) added across {len(units)} unit(s).", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("syllabus.index"))


@bp.post("/topics/add")
@login_required
def add_topic():
    require_csrf()
    try:
        subject = owned_subject(request.form.get("subject_id", type=int))
        title = request.form.get("title", "").strip()
        chapter = request.form.get("chapter_name", "").strip()
        unit = (request.form.get("unit_name") or "Unit 1").strip()[:120]
        status = request.form.get("status", "Pending")
        if not title or len(title) > 160 or not chapter or len(chapter) > 120:
            raise ValueError("Chapter and topic names are required.")
        if status not in STATUSES:
            raise ValueError("Choose a valid topic status.")
        db.session.add(Topic(
            user_id=current_user.id, subject_id=subject.id, unit_name=unit, title=title,
            chapter_name=chapter, status=status,
            deadline=parse_date(request.form.get("deadline"), "Deadline", optional=True),
        ))
        commit_changes()
        flash("Syllabus topic added.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("syllabus.index"))


@bp.post("/topics/<int:topic_id>/edit")
@login_required
def edit_topic(topic_id):
    require_csrf()
    topic = owned_topic(topic_id)
    try:
        subject = owned_subject(request.form.get("subject_id", type=int))
        title = request.form.get("title", "").strip()
        chapter = request.form.get("chapter_name", "").strip()
        unit = (request.form.get("unit_name") or topic.unit_name or "Unit 1").strip()[:120]
        status = request.form.get("status", "")
        if (
            not title or len(title) > 160 or not chapter or len(chapter) > 120
            or status not in STATUSES
        ):
            raise ValueError("Enter topic and chapter names and choose a valid status.")
        topic.subject_id, topic.unit_name, topic.title, topic.chapter_name, topic.status = (
            subject.id, unit, title, chapter, status
        )
        topic.deadline = parse_date(request.form.get("deadline"), "Deadline", optional=True)
        if status == "Completed":
            topic.revision_count += 1
            topic.last_revised_at = datetime.now(timezone.utc)
        commit_changes()
        flash("Syllabus topic updated.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("syllabus.index"))


@bp.post("/topics/<int:topic_id>/delete")
@login_required
def delete_topic(topic_id):
    require_csrf()
    db.session.delete(owned_topic(topic_id))
    commit_changes()
    flash("Topic deleted.", "success")
    return redirect(url_for("syllabus.index"))
