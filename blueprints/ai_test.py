import json
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from blueprints.marks import category_for
from common import commit_changes, owned_subject, owned_topic, require_csrf
from extensions import db
from models import Mark, Subject, TestAttempt, Topic, TopicMastery
from services.ai_engine import (
    evaluate_conceptual_answer,
    generate_ai_recommendations,
    generate_topic_quiz,
)

bp = Blueprint("ai_test", __name__, url_prefix="/tests")


def _owned_attempt(attempt_id):
    return TestAttempt.query.filter_by(id=attempt_id, user_id=current_user.id).first_or_404()


def _recent_question_stems(subject_id, topic_id=None):
    query = TestAttempt.query.filter_by(user_id=current_user.id, subject_id=subject_id)
    if topic_id:
        query = query.filter_by(topic_id=topic_id)
    stems = []
    for past in query.order_by(TestAttempt.created_at.desc()).limit(5).all():
        try:
            for q in json.loads(past.questions_json or "[]"):
                if q.get("question"):
                    stems.append(q["question"])
        except ValueError:
            continue
    return stems


def _create_and_start_quiz(subject, topic=None, count=10, difficulty="Medium", question_type="Mixed"):
    count = count if count in (5, 10, 20) else 10
    difficulty = difficulty if difficulty in ("Easy", "Medium", "Hard") else "Medium"
    question_type = question_type if question_type in ("MCQ", "Conceptual", "Mixed") else "Mixed"

    syllabus_topics = [
        t.title for t in Topic.query.filter_by(user_id=current_user.id, subject_id=subject.id).all()
    ]
    exclude = _recent_question_stems(subject.id, topic.id if topic else None)

    questions, source = generate_topic_quiz(
        subject_name=subject.name,
        topic_name=topic.title if topic else None,
        count=count,
        difficulty=difficulty,
        question_type=question_type,
        syllabus_topics=syllabus_topics,
        exclude_questions=exclude,
    )
    attempt = TestAttempt(
        user_id=current_user.id,
        subject_id=subject.id,
        topic_id=topic.id if topic else None,
        subject_name=subject.name,
        topic_name=topic.title if topic else "",
        difficulty=difficulty,
        question_type=question_type,
        time_limit_minutes=count,
        time_spent_seconds=0,
        source=source,
        total_questions=len(questions),
        correct_count=0,
        percentage=0.0,
        category="In Progress",
        questions_json=json.dumps(questions),
        answers_json="{}",
        topic_breakdown_json="[]",
        weak_topics_json="[]",
        ai_feedback="",
    )
    db.session.add(attempt)
    db.session.commit()
    return attempt


@bp.get("/")
@login_required
def index():
    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name).all()
    topics = Topic.query.filter_by(user_id=current_user.id).order_by(Topic.subject_id, Topic.title).all()
    attempts = (
        TestAttempt.query.filter(
            TestAttempt.user_id == current_user.id,
            TestAttempt.category != "In Progress",
        )
        .order_by(TestAttempt.created_at.desc())
        .limit(15)
        .all()
    )
    history = []
    for item in attempts:
        try:
            weak_topics = json.loads(item.weak_topics_json or "[]")
        except ValueError:
            weak_topics = []
        history.append({"attempt": item, "weak_topics": weak_topics})

    masteries = (
        TopicMastery.query.filter_by(user_id=current_user.id)
        .order_by(TopicMastery.accuracy.asc(), TopicMastery.last_attempted_at.desc())
        .all()
    )
    weak_masteries = [m for m in masteries if m.status == "Weak"]
    strong_masteries = [m for m in masteries if m.status == "Strong"]
    marks = Mark.query.filter_by(user_id=current_user.id).order_by(Mark.exam_date.desc()).limit(20).all()
    recommendations = generate_ai_recommendations(masteries, attempts, marks)

    return render_template(
        "ai_test.html",
        subjects=subjects,
        topics=topics,
        history=history,
        weak_masteries=weak_masteries,
        strong_masteries=strong_masteries,
        recommendations=recommendations,
        mode="home",
    )


def _check_quiz_entitlement():
    from services.subscription_service import FREE_DAILY_AI_QUIZZES, get_user_subscription_state
    sub_state = get_user_subscription_state(current_user.id)
    if sub_state["is_premium"]:
        return True
    day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    today_count = TestAttempt.query.filter(
        TestAttempt.user_id == current_user.id,
        TestAttempt.created_at >= day_start,
    ).count()
    return today_count < FREE_DAILY_AI_QUIZZES


@bp.get("/topic/<int:topic_id>")
@login_required
def topic_quiz(topic_id):
    if not _check_quiz_entitlement():
        flash("You've reached today's Free plan AI quiz limit (5/day). Upgrade to StudySphere Pro for unlimited AI quizzes.", "error")
        return redirect(url_for("ai_test.index", upgrade="1"))
    topic = owned_topic(topic_id)
    subject = owned_subject(topic.subject_id)
    count = request.args.get("count", 10, type=int)
    difficulty = request.args.get("difficulty", "").strip()
    question_type = request.args.get("question_type", "Mixed").strip()

    if not difficulty:
        mastery = TopicMastery.query.filter_by(
            user_id=current_user.id, subject_id=subject.id, topic_name=topic.title
        ).first()
        difficulty = mastery.recommended_difficulty if mastery else "Medium"

    attempt = _create_and_start_quiz(
        subject=subject,
        topic=topic,
        count=count,
        difficulty=difficulty,
        question_type=question_type,
    )
    return redirect(url_for("ai_test.view_attempt", attempt_id=attempt.id))


@bp.post("/generate")
@login_required
def generate():
    require_csrf()
    if not _check_quiz_entitlement():
        flash("You've reached today's Free plan AI quiz limit (5/day). Upgrade to StudySphere Pro for unlimited AI quizzes.", "error")
        return redirect(url_for("ai_test.index", upgrade="1"))
    subject_id = request.form.get("subject_id", type=int)
    if not subject_id:
        flash("Please select a subject to generate a quiz.", "error")
        return redirect(url_for("ai_test.index"))
    subject = owned_subject(subject_id)
    topic_id = request.form.get("topic_id", type=int)
    topic = owned_topic(topic_id) if topic_id else None
    if topic and topic.subject_id != subject.id:
        topic = None

    count = request.form.get("count", 10, type=int)
    difficulty = request.form.get("difficulty", "Medium").strip()
    question_type = request.form.get("question_type", "Mixed").strip()

    if difficulty == "Adaptive" and topic:
        mastery = TopicMastery.query.filter_by(
            user_id=current_user.id, subject_id=subject.id, topic_name=topic.title
        ).first()
        difficulty = mastery.recommended_difficulty if mastery else "Medium"

    attempt = _create_and_start_quiz(
        subject=subject,
        topic=topic,
        count=count,
        difficulty=difficulty,
        question_type=question_type,
    )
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
        q_type = q.get("type", "mcq")
        raw_ans = answers.get(qid)
        if q_type == "conceptual":
            ans_obj = raw_ans if isinstance(raw_ans, dict) else {"text": str(raw_ans or ""), "is_correct": False, "feedback": ""}
            review.append({
                **q,
                "type": "conceptual",
                "user_text": ans_obj.get("text", ""),
                "is_correct": bool(ans_obj.get("is_correct")),
                "concept_feedback": ans_obj.get("feedback", ""),
            })
        else:
            selected = int(raw_ans) if raw_ans is not None and str(raw_ans).isdigit() else None
            is_correct = selected is not None and selected == int(q["correct_index"])
            review.append({
                **q,
                "type": "mcq",
                "selected_index": selected,
                "is_correct": is_correct,
            })

    prior_attempts = (
        TestAttempt.query.filter(
            TestAttempt.user_id == current_user.id,
            TestAttempt.subject_id == attempt.subject_id,
            TestAttempt.category != "In Progress",
            TestAttempt.id < attempt.id,
        )
        .order_by(TestAttempt.id.desc())
        .limit(5)
        .all()
    )
    previous_attempt = prior_attempts[0] if prior_attempts else None
    score_delta = round(attempt.percentage - previous_attempt.percentage, 1) if previous_attempt else None

    return render_template(
        "ai_test.html",
        mode="result",
        attempt=attempt,
        review=review,
        topic_breakdown=topic_breakdown,
        weak_topics=weak_topics,
        previous_attempt=previous_attempt,
        score_delta=score_delta,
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
        q_type = q.get("type", "mcq")
        if q_type == "conceptual":
            user_text = request.form.get(f"q_{qid}", "").strip()
            is_correct, fb = evaluate_conceptual_answer(q, user_text)
            answers[qid] = {"text": user_text, "is_correct": is_correct, "feedback": fb}
        else:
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

        topic_label = q.get("topic") or attempt.topic_name or attempt.subject_name
        bucket = topic_stats.setdefault(topic_label, {"topic": topic_label, "total": 0, "correct": 0})
        bucket["total"] += 1
        if is_correct:
            bucket["correct"] += 1

    total_q = max(len(questions), 1)
    percentage = round((correct_count / total_q) * 100, 2)
    category = category_for(percentage)
    time_spent = request.form.get("time_spent_seconds", 0, type=int) or 0

    topic_breakdown = []
    weak_topics = []
    existing_topics = {}
    if attempt.subject_id:
        for t in Topic.query.filter_by(user_id=current_user.id, subject_id=attempt.subject_id).all():
            existing_topics[t.title.strip().lower()] = t

    today = date.today()
    now_utc = datetime.now(timezone.utc)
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

        matched_topic = existing_topics.get(topic_name.strip().lower())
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
            if t_pct <= 50 and not matched_topic:
                matched_topic = Topic(
                    user_id=current_user.id,
                    subject_id=attempt.subject_id,
                    unit_name="AI Weak Topic",
                    chapter_name="Revision Queue",
                    title=topic_name[:160],
                    status="Pending",
                    deadline=today + timedelta(days=3),
                )
                db.session.add(matched_topic)
                db.session.flush()
                existing_topics[topic_name.strip().lower()] = matched_topic
            elif matched_topic:
                matched_topic.revision_count += 1
                matched_topic.last_revised_at = now_utc

        # Update persistent TopicMastery for multi-attempt tracking & adaptive difficulty
        mastery = TopicMastery.query.filter_by(
            user_id=current_user.id,
            subject_id=attempt.subject_id,
            topic_name=topic_name[:160],
        ).first()
        if not mastery:
            mastery = TopicMastery(
                user_id=current_user.id,
                subject_id=attempt.subject_id,
                topic_id=matched_topic.id if matched_topic else attempt.topic_id,
                subject_name=attempt.subject_name,
                topic_name=topic_name[:160],
                attempts_count=0,
                total_questions=0,
                total_correct=0,
                last_score=t_pct,
                previous_score=None,
                best_score=t_pct,
                accuracy=t_pct,
                status=t_cat,
                recommended_difficulty="Easy",
            )
            db.session.add(mastery)
        else:
            mastery.previous_score = mastery.last_score
            mastery.last_score = t_pct
            mastery.best_score = max(mastery.best_score, t_pct)

        mastery.attempts_count += 1
        mastery.total_questions += stat["total"]
        mastery.total_correct += stat["correct"]
        mastery.accuracy = round((mastery.total_correct / max(mastery.total_questions, 1)) * 100, 1)
        mastery.status = "Weak" if mastery.accuracy <= 50 else ("Average" if mastery.accuracy <= 70 else "Strong")
        mastery.recommended_difficulty = (
            "Easy" if mastery.accuracy <= 40 else ("Medium" if mastery.accuracy <= 75 else "Hard")
        )
        mastery.last_attempted_at = now_utc

    topic_breakdown.sort(key=lambda item: item["percentage"])
    attempt.answers_json = json.dumps(answers)
    attempt.correct_count = correct_count
    attempt.total_questions = len(questions)
    attempt.percentage = percentage
    attempt.category = category
    attempt.time_spent_seconds = max(0, time_spent)
    attempt.topic_breakdown_json = json.dumps(topic_breakdown)
    attempt.weak_topics_json = json.dumps(weak_topics)
    attempt.ai_feedback = (
        f"Focus next on {', '.join(weak_topics[:3])}."
        if weak_topics
        else "Great accuracy! Try a Hard-level quiz to lock in retention."
    )
    commit_changes()

    flash(f"Quiz evaluated: {correct_count}/{len(questions)} ({percentage:.0f}% · {category}).", "success")
    return redirect(url_for("ai_test.view_attempt", attempt_id=attempt.id))
