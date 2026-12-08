from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from common import commit_changes, owned_subject, parse_date, parse_float, require_csrf
from extensions import db
from models import Mark, Subject

bp = Blueprint("marks", __name__, url_prefix="/marks")


def category_for(percentage):
    if percentage <= 40:
        return "Weak"
    if percentage <= 70:
        return "Average"
    return "Strong"


def recommendations(marks):
    if not marks:
        return ["Add a result to unlock personalized performance guidance."]
    average = sum(item.percentage for item in marks) / len(marks)
    weak = [item for item in marks if item.percentage <= 40]
    moderate = [item for item in marks if 40 < item.percentage <= 70]
    suggestions = []
    if weak:
        names = ", ".join(sorted({item.topic_name for item in weak[:3]}))
        suggestions.append(
            f"High priority: revisit {names}. Add 3 focused hours this week and revise every 2 days."
        )
    if moderate:
        suggestions.append("Schedule two active-recall sessions each week for topics below 71%.")
    if average >= 71:
        suggestions.append("Your average is on track. Keep a weekly mixed-practice review to retain it.")
    if len(marks) > 1:
        ordered = sorted(marks, key=lambda item: (item.exam_date, item.created_at))
        delta = ordered[-1].percentage - ordered[-2].percentage
        suggestions.append(f"Latest result changed {delta:+.1f} percentage points from the previous test.")
    return suggestions


@bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name).all()
    if request.method == "POST":
        require_csrf()
        try:
            subject = owned_subject(request.form.get("subject_id", type=int))
            topic_name = request.form.get("topic_name", "").strip()
            max_marks = parse_float(request.form.get("max_marks"), "Maximum marks", 0.01)
            obtained = parse_float(request.form.get("obtained_marks"), "Obtained marks", 0)
            exam_date = parse_date(request.form.get("exam_date"), "Exam date")
            if not topic_name or len(topic_name) > 160:
                raise ValueError("Topic name is required and must be under 160 characters.")
            if obtained > max_marks:
                raise ValueError("Obtained marks cannot exceed maximum marks.")
            percentage = round(obtained / max_marks * 100, 2)
            db.session.add(Mark(
                user_id=current_user.id, subject_id=subject.id, topic_name=topic_name,
                max_marks=max_marks, obtained_marks=obtained, percentage=percentage,
                category=category_for(percentage), exam_date=exam_date,
            ))
            commit_changes()
            flash("Performance result saved.", "success")
            return redirect(url_for("marks.index"))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "error")
    marks = Mark.query.filter_by(user_id=current_user.id).order_by(
        Mark.exam_date.desc(), Mark.created_at.desc()
    ).all()
    return render_template(
        "marks.html", subjects=subjects, marks=marks, advice=recommendations(marks), today=date.today()
    )


@bp.post("/<int:mark_id>/edit")
@login_required
def edit(mark_id):
    require_csrf()
    mark = Mark.query.filter_by(id=mark_id, user_id=current_user.id).first_or_404()
    try:
        subject = owned_subject(request.form.get("subject_id", type=int))
        max_marks = parse_float(request.form.get("max_marks"), "Maximum marks", 0.01)
        obtained = parse_float(request.form.get("obtained_marks"), "Obtained marks", 0)
        if obtained > max_marks:
            raise ValueError("Obtained marks cannot exceed maximum marks.")
        name = request.form.get("topic_name", "").strip()
        if not name or len(name) > 160:
            raise ValueError("Topic name is required and must be under 160 characters.")
        mark.subject_id, mark.topic_name = subject.id, name
        mark.max_marks, mark.obtained_marks = max_marks, obtained
        mark.percentage = round(obtained / max_marks * 100, 2)
        mark.category = category_for(mark.percentage)
        mark.exam_date = parse_date(request.form.get("exam_date"), "Exam date")
        commit_changes()
        flash("Result updated.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("marks.index"))


@bp.post("/<int:mark_id>/delete")
@login_required
def delete(mark_id):
    require_csrf()
    mark = Mark.query.filter_by(id=mark_id, user_id=current_user.id).first_or_404()
    db.session.delete(mark)
    commit_changes()
    flash("Result deleted.", "success")
    return redirect(url_for("marks.index"))
