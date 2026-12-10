import json
from datetime import date, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from blueprints.marks import category_for
from common import commit_changes, owned_subject, require_csrf
from extensions import db
from models import Mark, Subject, TestAttempt, Topic
from services.question_bank import generate_subject_test

bp = Blueprint("ai_test", __name__, url_prefix="/tests")


def _owned_attempt(attempt_id):
    return TestAttempt.query.filter_by(id=attempt_id, user_id=current_user.id).first_or_404()


@bp.get("/")
@login_required
def index():
    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name).all()
    attempts = (
        TestAttempt.query.filter(
            TestAttempt.user_id == current_user.id,
            TestAttempt.category != "In Progress",
        )
        .order_by(TestAttempt.created_at.desc())
        .limit(12)
        .all()
    )
    history = []
    for item in attempts:
        try:
            weak_topics = json.loads(item.weak_topics_json or "[]")
        except ValueError:
            weak_topics = []
        history.append({"attempt": item, "weak_topics": weak_topics})
    return render_template("ai_test.html", subjects=subjects, history=history, mode="home")


@bp.post("/generate")
@login_required
def generate():
    require_csrf()
    subject_id = request.form.get("subject_id", type=int)
    if not subject_id:
        flash("Please select a subject to generate a test.", "error")
        return redirect(url_for("ai_test.index"))
    subject = owned_subject(subject_id)
    topic_titles = [
        t.title for t in Topic.query.filter_by(user_id=current_user.id, subject_id=subject.id).all()
    ]
    questions, source = generate_subject_test(subject.name, topic_titles=topic_titles)
    attempt = TestAttempt(
        user_id=current_user.id,
        subject_id=subject.id,
        subject_name=subject.name,
        source=source,
        total_questions=len(questions),
        correct_count=0,
        percentage=0.0,
        category="In Progress",
        questions_json=json.dumps(questions),
        answers_json="{}",
        topic_breakdown_json="[]",
        weak_topics_json="[]",
    )
    db.session.add(attempt)
    db.session.commit()
    return redirect(url_for("ai_test.view_attempt", attempt_id=attempt.id))


@bp.get("/<int:attempt_id>")
@login_required
def view_attempt(attempt_id):
    attempt = _owned_attempt(attempt_id)
    questions = json.loads(attempt.questions_json or "[]")
    answers = json.loads(attempt.answers_json or "{}")
    topic_breakdown = json.loads(attempt.topic_breakdown_json or "[]")
    weak_topics = json.loads(attempt.weak_topics_json or "[]")
    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name).all()

    if attempt.category == "In Progress":
        return render_template(
            "ai_test.html",
            mode="take",
            attempt=attempt,
            questions=questions,
            subjects=subjects,
        )

    review = []
    for q in questions:
        qid = str(q["id"])
        selected = answers.get(qid)
        is_correct = selected is not None and int(selected) == int(q["correct_index"])
        review.append({
            **q,
            "selected_index": int(selected) if selected is not None else None,
            "is_correct": is_correct,
        })

    return render_template(
        "ai_test.html",
        mode="result",
        attempt=attempt,
        review=review,
        topic_breakdown=topic_breakdown,
        weak_topics=weak_topics,
        subjects=subjects,
    )


@bp.post("/<int:attempt_id>/submit")
@login_required
def submit(attempt_id):
    require_csrf()
    attempt = _owned_attempt(attempt_id)
    if attempt.category != "In Progress":
        return redirect(url_for("ai_test.view_attempt", attempt_id=attempt.id))

    questions = json.loads(attempt.questions_json or "[]")
    answers = {}
    correct_count = 0
    topic_stats = {}

    for q in questions:
        qid = str(q["id"])
        raw_val = request.form.get(f"q_{qid}")
        selected = None
        if raw_val is not None and raw_val.isdigit():
            idx = int(raw_val)
            if 0 <= idx < len(q["options"]):
                selected = idx
        answers[qid] = selected
        is_correct = selected is not None and selected == int(q["correct_index"])
        if is_correct:
            correct_count += 1

        topic = q.get("topic") or attempt.subject_name
        bucket = topic_stats.setdefault(topic, {"topic": topic, "total": 0, "correct": 0})
        bucket["total"] += 1
        if is_correct:
            bucket["correct"] += 1

    total_q = max(len(questions), 1)
    percentage = round((correct_count / total_q) * 100, 2)
    category = category_for(percentage)

    topic_breakdown = []
    weak_topics = []
    existing_topics = {}
    if attempt.subject_id:
        for t in Topic.query.filter_by(user_id=current_user.id, subject_id=attempt.subject_id).all():
            existing_topics[t.title.strip().lower()] = t

    today = date.today()
    for topic_name, stat in topic_stats.items():
        t_pct = round((stat["correct"] / stat["total"]) * 100, 2)
        t_cat = category_for(t_pct)
        entry = {
            "topic": topic_name,
            "correct": stat["correct"],
            "total": stat["total"],
            "percentage": t_pct,
            "category": t_cat,
        }
        topic_breakdown.append(entry)
        if t_pct <= 50:
            weak_topics.append(topic_name)

        if attempt.subject_id:
            db.session.add(Mark(
                user_id=current_user.id,
                subject_id=attempt.subject_id,
                topic_name=topic_name[:160],
                max_marks=float(stat["total"]),
                obtained_marks=float(stat["correct"]),
                percentage=t_pct,
                category=t_cat,
                exam_date=today,
            ))
            if t_pct <= 50 and topic_name.strip().lower() not in existing_topics:
                new_topic = Topic(
                    user_id=current_user.id,
                    subject_id=attempt.subject_id,
                    chapter_name="AI Test Focus",
                    title=topic_name[:160],
                    status="Pending",
                    deadline=today + timedelta(days=3),
                )
                db.session.add(new_topic)
                existing_topics[topic_name.strip().lower()] = new_topic

    topic_breakdown.sort(key=lambda item: item["percentage"])
    attempt.answers_json = json.dumps(answers)
    attempt.correct_count = correct_count
    attempt.total_questions = len(questions)
    attempt.percentage = percentage
    attempt.category = category
    attempt.topic_breakdown_json = json.dumps(topic_breakdown)
    attempt.weak_topics_json = json.dumps(weak_topics)
    commit_changes()

    flash(f"Test evaluated: {correct_count}/{len(questions)} ({percentage:.0f}% · {category}).", "success")
    return redirect(url_for("ai_test.view_attempt", attempt_id=attempt.id))
