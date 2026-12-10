from datetime import date, datetime, time, timedelta, timezone

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import case
from common import commit_changes, parse_date
from extensions import cache, db
from models import (
    ExamPack,
    Flashcard,
    FocusSession,
    Mark,
    ReferralLog,
    StudyPlan,
    Subject,
    Task,
    TestAttempt,
    Topic,
    TopicMastery,
    User,
)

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

    # Study XP Level & Achievement Badges
    user_obj = db.session.get(User, user_id)
    streak_days = getattr(user_obj, "streak_count", 0) or 0
    quiz_count = TestAttempt.query.filter(
        TestAttempt.user_id == user_id,
        TestAttempt.category != "In Progress",
    ).count()
    exam_pack_count = ExamPack.query.filter_by(user_id=user_id).count()
    mastered_cards = Flashcard.query.filter_by(user_id=user_id, mastery_level="Mastered").count()
    referral_count = ReferralLog.query.filter_by(referrer_id=user_id).count()

    xp = (
        completed * 25
        + len(all_sessions) * 15
        + quiz_count * 30
        + exam_pack_count * 40
        + mastered_cards * 10
        + streak_days * 20
        + referral_count * 100
    )
    level_titles = [
        (0, 1, "Novice Scholar"),
        (100, 2, "Focused Explorer"),
        (250, 3, "Consistent Learner"),
        (500, 4, "Exam Strategist"),
        (900, 5, "Campus Achiever"),
        (1500, 6, "Honor Roll Topper"),
        (2500, 7, "StudySphere Grandmaster"),
    ]
    level_num, level_name, next_xp = 1, "Novice Scholar", 100
    prev_xp = 0
    for idx_lv, (threshold, lv, title_lv) in enumerate(level_titles):
        if xp >= threshold:
            level_num, level_name, prev_xp = lv, title_lv, threshold
            next_xp = level_titles[idx_lv + 1][0] if idx_lv + 1 < len(level_titles) else threshold + 1000
    span = max(1, next_xp - prev_xp)
    xp_pct = min(100, round(((xp - prev_xp) / span) * 100))

    badges = [
        {"icon": "🔥", "name": "Streak Starter", "desc": "3+ day streak", "unlocked": streak_days >= 3},
        {"icon": "🎯", "name": "Deep Focus Monk", "desc": "1+ hour focused", "unlocked": total_focus_mins >= 60},
        {"icon": "⚡", "name": "Quiz Ace", "desc": "Complete an AI quiz", "unlocked": quiz_count >= 1},
        {"icon": "📄", "name": "PDF Ninja", "desc": "Create an Exam Pack", "unlocked": exam_pack_count >= 1},
        {"icon": "🗂️", "name": "Memory Master", "desc": "Master 3+ flashcards", "unlocked": mastered_cards >= 3},
        {"icon": "🎁", "name": "Ambassador", "desc": "Refer a classmate", "unlocked": referral_count >= 1},
    ]
    unlocked_count = sum(1 for b in badges if b["unlocked"])

    return {
        "subjects": subjects, "average": avg, "mark_count": len(marks),
        "completed": completed, "total_topics": total_topics, "pending": pending,
        "schedule": schedule, "tasks": tasks, "recent": recent, "labels": labels,
        "hours": focus_rows,
        "focus_today": round(focus_rows[-1], 1),
        "total_focus_hours": total_focus_hours,
        "weak_names": weak_names,
        "activity": activity[:4],
        "xp": {
            "total": xp,
            "level": level_num,
            "title": level_name,
            "next_xp": next_xp,
            "pct": xp_pct,
            "unlocked_count": unlocked_count,
            "badges": badges,
        },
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
    today = date.today()
    exam_countdown = None
    if current_user.next_exam_date:
        days_left = (current_user.next_exam_date - today).days
        if days_left <= 0:
            urgency = "urgent"
            label = "Exam day!" if days_left == 0 else f"{abs(days_left)}d ago"
            progress_pct = 100
        elif days_left <= 7:
            urgency = "urgent"
            label = f"{days_left} day{'s' if days_left != 1 else ''} left"
            progress_pct = min(98, max(78, 100 - days_left * 3))
        elif days_left <= 21:
            urgency = "soon"
            label = f"{days_left} days left"
            progress_pct = min(78, max(45, 100 - days_left * 2))
        else:
            urgency = "calm"
            label = f"{days_left} days left"
            progress_pct = max(12, min(45, 100 - days_left))
        exam_countdown = {
            "name": current_user.exam_name or "Upcoming Exam",
            "date": current_user.next_exam_date,
            "days_left": days_left,
            "label": label,
            "urgency": urgency,
            "progress_pct": progress_pct,
        }
    return render_template("dashboard.html", data=data, today=today, exam_countdown=exam_countdown)


@bp.post("/exam-countdown")
@login_required
def save_exam_countdown():
    if request.form.get("clear") == "1":
        current_user.exam_name = ""
        current_user.next_exam_date = None
        commit_changes()
        flash("Exam countdown cleared.", "success")
        return redirect(url_for("dashboard.index"))

    exam_name = (request.form.get("exam_name") or "").strip()[:120]
    try:
        exam_date = parse_date(request.form.get("next_exam_date"), "Exam date", optional=True)
    except ValueError:
        exam_date = None
    if not exam_date:
        flash("Please choose a valid exam date.", "error")
        return redirect(url_for("dashboard.index"))

    current_user.exam_name = exam_name or "Semester Finals"
    current_user.next_exam_date = exam_date
    commit_changes()
    flash(f"Exam countdown set for {current_user.exam_name} ({exam_date.strftime('%d %b %Y')}).", "success")
    return redirect(url_for("dashboard.index"))
