from datetime import date, datetime, time, timedelta, timezone

from flask import Blueprint, render_template
from flask_login import current_user, login_required
from sqlalchemy import case
from extensions import cache
from models import FocusSession, Mark, StudyPlan, Subject, Task, TestAttempt, Topic, TopicMastery

bp = Blueprint("dashboard", __name__)


@cache.memoize(timeout=240)
def dashboard_data(user_id):
    subjects = Subject.query.filter_by(user_id=user_id).count()
    marks = Mark.query.filter_by(user_id=user_id).all()
    avg = round(sum(m.percentage for m in marks) / len(marks), 1) if marks else 0
    completed = Topic.query.filter_by(user_id=user_id, status="Completed").count()
    total_topics = Topic.query.filter_by(user_id=user_id).count()
    pending = Topic.query.filter_by(user_id=user_id, status="Pending").count()
    today = date.today()
    schedule_rows = StudyPlan.query.filter_by(user_id=user_id, scheduled_date=today).order_by(
        StudyPlan.start_time.asc()
    ).all()
    schedule = [{
        "title": item.title,
        "subject_name": item.subject.name if item.subject else "Independent study",
        "start_time": item.start_time.strftime("%I:%M %p") if item.start_time else "Flexible",
        "duration_hours": item.duration_hours,
        "priority": item.priority,
    } for item in schedule_rows]
    task_rows = Task.query.filter_by(user_id=user_id, due_date=today, is_completed=False).order_by(
        case((Task.priority == "High", 0), (Task.priority == "Medium", 1), else_=2)
    ).all()
    tasks = [{"id": item.id, "title": item.title, "priority": item.priority} for item in task_rows]
    recent_rows = Mark.query.filter_by(user_id=user_id).order_by(Mark.created_at.desc()).limit(5).all()
    recent = [{
        "topic_name": item.topic_name,
        "subject_name": item.subject.name,
        "subject_color": item.subject.color,
        "exam_date": item.exam_date,
        "percentage": item.percentage,
        "category": item.category,
    } for item in recent_rows]

    all_sessions = FocusSession.query.filter_by(user_id=user_id, completed=True).all()
    total_focus_mins = sum(s.duration_minutes for s in all_sessions)
    total_focus_hours = round(total_focus_mins / 60, 1)

    weak_masteries = (
        TopicMastery.query.filter_by(user_id=user_id, status="Weak")
        .order_by(TopicMastery.accuracy.asc())
        .limit(3)
        .all()
    )
    weak_names = [m.topic_name for m in weak_masteries]
    if not weak_names:
        weak_names = [m.topic_name for m in marks if m.category == "Weak"][:3]

    recent_quizzes = (
        TestAttempt.query.filter(
            TestAttempt.user_id == user_id,
            TestAttempt.category != "In Progress",
        )
        .order_by(TestAttempt.created_at.desc())
        .limit(3)
        .all()
    )
    activity = []
    for q in recent_quizzes:
        activity.append({
            "icon": "✦",
            "tone": "green" if q.percentage >= 70 else ("amber" if q.percentage >= 40 else "red"),
            "title": f"Quiz: {q.topic_name or q.subject_name} ({q.percentage:.0f}%)",
            "meta": f"{q.correct_count}/{q.total_questions} correct · {q.created_at.strftime('%b %d')}",
        })
    for m in recent_rows[:3]:
        activity.append({
            "icon": "◔",
            "tone": "purple",
            "title": f"{m.subject.name}: {m.topic_name} ({m.percentage:.0f}%)",
            "meta": f"{m.category} · {m.exam_date.strftime('%b %d')}",
        })

    labels = [(today - timedelta(days=i)).strftime("%a") for i in range(6, -1, -1)]
    focus_rows = db_weekly_focus(user_id, today)
    return {
        "subjects": subjects, "average": avg, "mark_count": len(marks),
        "completed": completed, "total_topics": total_topics, "pending": pending,
        "schedule": schedule, "tasks": tasks, "recent": recent, "labels": labels,
        "hours": focus_rows,
        "focus_today": round(focus_rows[-1], 1),
        "total_focus_hours": total_focus_hours,
        "weak_names": weak_names,
        "activity": activity[:4],
    }


def db_weekly_focus(user_id, today):
    start = datetime.combine(today - timedelta(days=6), time.min, tzinfo=timezone.utc)
    sessions = FocusSession.query.filter(
        FocusSession.user_id == user_id,
        FocusSession.completed.is_(True),
        FocusSession.completed_at >= start,
    ).all()
    minutes_by_day = {today - timedelta(days=i): 0 for i in range(6, -1, -1)}
    for session_item in sessions:
        day = session_item.completed_at.date()
        if day in minutes_by_day:
            minutes_by_day[day] += session_item.duration_minutes
    return [round(minutes_by_day[today - timedelta(days=i)] / 60, 1) for i in range(6, -1, -1)]


@bp.get("/")
@bp.get("/dashboard")
@login_required
def index():
    data = dashboard_data(current_user.id)
    return render_template("dashboard.html", data=data, today=date.today())
