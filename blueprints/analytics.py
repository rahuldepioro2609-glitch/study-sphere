from collections import defaultdict
from datetime import date, timedelta

from flask import Blueprint, render_template
from flask_login import current_user, login_required

from extensions import cache
from models import FocusSession, Mark, Subject, TestAttempt, Topic, TopicMastery
from services.ai_engine import generate_ai_recommendations

bp = Blueprint("analytics", __name__, url_prefix="/analytics")


@cache.memoize(timeout=300)
def analytics_data(user_id):
    subjects = Subject.query.filter_by(user_id=user_id).order_by(Subject.name).all()
    marks = Mark.query.filter_by(user_id=user_id).order_by(Mark.exam_date, Mark.created_at).all()
    attempts = (
        TestAttempt.query.filter(
            TestAttempt.user_id == user_id,
            TestAttempt.category != "In Progress",
        )
        .order_by(TestAttempt.created_at.asc())
        .all()
    )
    masteries = (
        TopicMastery.query.filter_by(user_id=user_id)
        .order_by(TopicMastery.accuracy.asc())
        .all()
    )

    today = date.today()
    week_labels = [(today - timedelta(days=i)).strftime("%a") for i in range(6, -1, -1)]
    week_hours = []
    month_keys = []
    for offset in range(5, -1, -1):
        year, month = today.year, today.month - offset
        while month <= 0:
            year -= 1
            month += 12
        month_keys.append((year, month))
    month_labels = [date(year, month, 1).strftime("%b") for year, month in month_keys]
    month_totals = {key: 0.0 for key in month_keys}
    sessions = FocusSession.query.filter_by(user_id=user_id, completed=True).all()
    for day_offset in range(6, -1, -1):
        day = today - timedelta(days=day_offset)
        week_hours.append(round(sum(
            s.duration_minutes for s in sessions if s.completed_at.date() == day
        ) / 60, 2))
    for s in sessions:
        key = (s.completed_at.date().year, s.completed_at.date().month)
        if key in month_totals:
            month_totals[key] += s.duration_minutes / 60
    month_hours = [month_totals[key] for key in month_keys]
    subject_scores = []
    for subject in subjects:
        rows = [m.percentage for m in marks if m.subject_id == subject.id]
        if rows:
            subject_scores.append({"label": subject.name, "value": round(sum(rows) / len(rows), 1)})
    completed = Topic.query.filter_by(user_id=user_id, status="Completed").count()
    remaining = Topic.query.filter(Topic.user_id == user_id, Topic.status != "Completed").count()
    weak = sum(m.category == "Weak" for m in marks)
    strong = sum(m.category == "Strong" for m in marks)
    trend = [{"label": m.exam_date.strftime("%b %d"), "value": m.percentage} for m in marks]
    topic_scores = [{"label": m.topic_name, "value": m.percentage} for m in marks[-10:]]
    quiz_history = [
        {"label": f"{a.subject_name[:10]} ({a.created_at.strftime('%b %d')})", "value": a.percentage}
        for a in attempts[-12:]
    ]
    mastery_topics = [
        {"label": m.topic_name[:18], "value": m.accuracy}
        for m in masteries[:10]
    ]
    focus_modes = defaultdict(int)
    for item in sessions:
        focus_modes[item.mode] += 1
    average = sum(m.percentage for m in marks) / len(marks) if marks else 0
    delta = (marks[-1].percentage - marks[0].percentage) if len(marks) > 1 else 0
    score_low = max(0, round(average + min(delta, 0) * 0.25))
    score_high = min(100, round(average + max(delta, 0) * 0.5 + 5))
    estimates = {
        "low": score_low,
        "high": score_high,
        "rank_low": max(1, 101 - score_high),
        "rank_high": max(1, 101 - score_low),
        "delta": round(delta, 1),
        "basis": (
            "Score range uses a simple first-to-latest trend. Illustrative rank assumes 100 students "
            "and maps each score point to one rank; neither estimate is official or guaranteed."
        ),
    }
    ai_recommendations = generate_ai_recommendations(masteries, attempts, marks)
    return {
        "subject_scores": subject_scores, "topic_scores": topic_scores,
        "quiz_history": quiz_history, "mastery_topics": mastery_topics,
        "week_labels": week_labels, "week_hours": week_hours,
        "month_labels": month_labels, "month_hours": [round(x, 1) for x in month_hours],
        "completed": completed, "remaining": remaining, "weak": weak, "strong": strong,
        "trend": trend, "focus_modes": dict(focus_modes), "estimate": estimates,
        "marks_count": len(marks), "quiz_count": len(attempts),
        "ai_recommendations": ai_recommendations,
    }


@bp.get("/")
@login_required
def index():
    return render_template("analytics.html", data=analytics_data(current_user.id))
