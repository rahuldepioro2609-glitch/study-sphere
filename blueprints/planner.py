from datetime import date, datetime, time, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from common import (
    commit_changes, owned_plan, owned_subject, owned_topic, parse_date, parse_float,
    parse_time, require_csrf,
)
from extensions import cache
from extensions import db
from models import Mark, StudyPlan, Subject, Topic

bp = Blueprint("planner", __name__, url_prefix="/planner")
PLAN_TYPES = {"Daily", "Weekly", "Monthly", "Yearly"}
PRIORITIES = {"High", "Medium", "Low"}
PLAN_STATUSES = {"Pending", "Completed", "Rescheduled"}


@cache.memoize(timeout=300)
def plan_summary(user_id):
    results = Mark.query.filter_by(user_id=user_id).all()
    pending = Topic.query.filter(Topic.user_id == user_id, Topic.status != "Completed").count()
    weak_subjects = {
        mark.subject.name for mark in results if mark.percentage <= 40
    }
    if not results:
        return f"You have {pending} syllabus topics ready to plan. Add marks for more tailored recommendations."
    average = sum(mark.percentage for mark in results) / len(results)
    if weak_subjects:
        return (
            f"Prioritize {', '.join(sorted(weak_subjects))}: your results show topics at or below 40%. "
            f"Try spaced reviews across {pending} pending syllabus topics."
        )
    return f"Your recorded average is {average:.1f}%. Keep a balanced weekly mix across {pending} pending topics."


@bp.get("/")
@login_required
def index():
    period = request.args.get("period", "Weekly").title()
    if period not in PLAN_TYPES:
        period = "Weekly"
    today = date.today()
    if period == "Daily":
        start, end = today, today
    elif period == "Weekly":
        start, end = today - timedelta(days=today.weekday()), today + timedelta(days=6-today.weekday())
    elif period == "Monthly":
        start, end = today.replace(day=1), (today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    else:
        start, end = today.replace(month=1, day=1), today.replace(month=12, day=31)
    plans = StudyPlan.query.filter(
        StudyPlan.user_id == current_user.id,
        StudyPlan.scheduled_date >= start,
        StudyPlan.scheduled_date <= end,
    ).order_by(StudyPlan.scheduled_date, StudyPlan.start_time).all()
    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name).all()
    topics = Topic.query.filter_by(user_id=current_user.id).order_by(Topic.title).all()
    return render_template(
        "planner.html", plans=plans, subjects=subjects, topics=topics, period=period,
        today=today, tomorrow=today + timedelta(days=1), plan_types=sorted(PLAN_TYPES),
        plan_summary=plan_summary(current_user.id),
    )


def plan_values(form):
    subject_id = form.get("subject_id", type=int)
    topic_id = form.get("topic_id", type=int)
    subject = owned_subject(subject_id) if subject_id else None
    topic = owned_topic(topic_id) if topic_id else None
    if topic and subject and topic.subject_id != subject.id:
        raise ValueError("Selected topic does not belong to the selected subject.")
    if topic and not subject:
        subject = topic.subject
    title = form.get("title", "").strip()
    if not title or len(title) > 180:
        raise ValueError("Session title is required and must be under 180 characters.")
    plan_type = form.get("plan_type", "Daily")
    priority = form.get("priority", "Medium")
    if plan_type not in PLAN_TYPES or priority not in PRIORITIES:
        raise ValueError("Select a valid plan type and priority.")
    return {
        "subject_id": subject.id if subject else None,
        "topic_id": topic.id if topic else None,
        "title": title,
        "plan_type": plan_type,
        "scheduled_date": parse_date(form.get("scheduled_date"), "Scheduled date"),
        "start_time": parse_time(form.get("start_time")),
        "duration_hours": parse_float(form.get("duration_hours"), "Duration", 0.1, 16),
        "priority": priority,
    }


@bp.post("/add")
@login_required
def add():
    require_csrf()
    try:
        db.session.add(StudyPlan(user_id=current_user.id, **plan_values(request.form)))
        commit_changes()
        flash("Study session added.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("planner.index"))


@bp.post("/<int:plan_id>/edit")
@login_required
def edit(plan_id):
    require_csrf()
    plan = owned_plan(plan_id)
    try:
        for key, value in plan_values(request.form).items():
            setattr(plan, key, value)
        commit_changes()
        flash("Study session updated.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("planner.index"))


@bp.post("/<int:plan_id>/delete")
@login_required
def delete(plan_id):
    require_csrf()
    db.session.delete(owned_plan(plan_id))
    commit_changes()
    flash("Study session deleted.", "success")
    return redirect(url_for("planner.index"))


@bp.post("/<int:plan_id>/complete")
@login_required
def complete(plan_id):
    require_csrf()
    plan = owned_plan(plan_id)
    plan.status = "Completed"
    commit_changes()
    flash("Session marked completed.", "success")
    return redirect(url_for("planner.index"))


@bp.post("/<int:plan_id>/reschedule")
@login_required
def reschedule(plan_id):
    require_csrf()
    plan = owned_plan(plan_id)
    if plan.status == "Completed":
        flash("Completed sessions cannot be rescheduled.", "error")
        return redirect(url_for("planner.index"))
    try:
        plan.scheduled_date = parse_date(request.form.get("scheduled_date"), "Scheduled date")
        plan.status = "Rescheduled"
        commit_changes()
        flash("Session rescheduled.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("planner.index"))


@bp.post("/generate")
@login_required
def generate():
    require_csrf()
    topics = Topic.query.filter_by(user_id=current_user.id).filter(
        Topic.status != "Completed"
    ).all()
    if not topics:
        flash("Add pending syllabus topics before generating a plan.", "error")
        return redirect(url_for("planner.index"))
    marks = Mark.query.filter_by(user_id=current_user.id).order_by(Mark.exam_date.desc()).all()
    scores = {}
    for mark in marks:
        scores.setdefault(mark.subject_id, mark.percentage)
    topics.sort(key=lambda t: (
        scores.get(t.subject_id, 50),
        t.deadline or date.max,
        t.revision_count,
    ))
    today = date.today()
    for index, topic in enumerate(topics[:14]):
        scheduled = today + timedelta(days=index // 2)
        score = scores.get(topic.subject_id, 50)
        priority = "High" if score <= 40 or (topic.deadline and topic.deadline <= today + timedelta(days=7)) else "Medium"
        db.session.add(StudyPlan(
            user_id=current_user.id, subject_id=topic.subject_id, topic_id=topic.id,
            title=f"Review: {topic.title}", plan_type="Weekly", scheduled_date=scheduled,
            start_time=time(17 + (index % 2), 0), duration_hours=min(2.0, max(0.5, current_user.daily_study_goal_hours / 2)),
            priority=priority,
        ))
    commit_changes()
    flash(f"Generated {min(len(topics), 14)} sessions using weak scores and topic deadlines.", "success")
    return redirect(url_for("planner.index", period="Weekly"))
