from datetime import date, datetime, time, timedelta, timezone

from flask import Blueprint, render_template
from flask_login import current_user, login_required
from sqlalchemy import func

from extensions import db
from models import (
    ExamPack,
    Flashcard,
    FocusSession,
    ReferralLog,
    TestAttempt,
    Topic,
    User,
)

bp = Blueprint("leaderboard", __name__, url_prefix="/leaderboard")


def _level_for_xp(xp):
    tiers = [
        (0, 1, "Novice Scholar"),
        (100, 2, "Focused Explorer"),
        (250, 3, "Consistent Learner"),
        (500, 4, "Exam Strategist"),
        (900, 5, "Campus Achiever"),
        (1500, 6, "Honor Roll Topper"),
        (2500, 7, "StudySphere Grandmaster"),
    ]
    lv, title = 1, "Novice Scholar"
    for threshold, num, name in tiers:
        if xp >= threshold:
            lv, title = num, name
    return lv, title


def _display_name(user):
    if user.id == current_user.id:
        return user.name
    if getattr(user, "privacy_hide_email", False):
        parts = (user.name or "Student").split()
        first = parts[0]
        last_init = f" {parts[1][:1]}." if len(parts) > 1 else ""
        return f"{first}{last_init}"
    return user.name


@bp.get("/")
@login_required
def index():
    users = User.query.all()

    topics_map = dict(
        db.session.query(Topic.user_id, func.count(Topic.id))
        .filter(Topic.status == "Completed")
        .group_by(Topic.user_id)
        .all()
    )
    focus_map = dict(
        db.session.query(FocusSession.user_id, func.count(FocusSession.id))
        .filter(FocusSession.completed.is_(True))
        .group_by(FocusSession.user_id)
        .all()
    )
    focus_mins_map = dict(
        db.session.query(FocusSession.user_id, func.coalesce(func.sum(FocusSession.duration_minutes), 0))
        .filter(FocusSession.completed.is_(True))
        .group_by(FocusSession.user_id)
        .all()
    )
    quiz_map = dict(
        db.session.query(TestAttempt.user_id, func.count(TestAttempt.id))
        .filter(TestAttempt.category != "In Progress")
        .group_by(TestAttempt.user_id)
        .all()
    )
    pack_map = dict(
        db.session.query(ExamPack.user_id, func.count(ExamPack.id))
        .group_by(ExamPack.user_id)
        .all()
    )
    mastered_map = dict(
        db.session.query(Flashcard.user_id, func.count(Flashcard.id))
        .filter(Flashcard.mastery_level == "Mastered")
        .group_by(Flashcard.user_id)
        .all()
    )
    ref_map = dict(
        db.session.query(ReferralLog.referrer_id, func.count(ReferralLog.id))
        .group_by(ReferralLog.referrer_id)
        .all()
    )

    board = []
    for u in users:
        streak = u.streak_count or 0
        xp = (
            topics_map.get(u.id, 0) * 25
            + focus_map.get(u.id, 0) * 15
            + quiz_map.get(u.id, 0) * 30
            + pack_map.get(u.id, 0) * 40
            + mastered_map.get(u.id, 0) * 10
            + streak * 20
            + ref_map.get(u.id, 0) * 100
        )
        lv, title = _level_for_xp(xp)
        board.append({
            "user_id": u.id,
            "name": _display_name(u),
            "initial": (u.name or "S")[:1].upper(),
            "course": u.course or "Student",
            "semester": u.semester or "",
            "streak": streak,
            "focus_hours": round(focus_mins_map.get(u.id, 0) / 60, 1),
            "xp": xp,
            "level": lv,
            "level_title": title,
            "is_me": u.id == current_user.id,
        })

    board.sort(key=lambda r: (-r["xp"], -r["streak"], r["name"].lower()))
    for idx, row in enumerate(board, start=1):
        row["rank"] = idx

    my_entry = next((r for r in board if r["is_me"]), None)
    podium = board[:3]
    top_rows = board[:25]

    # Weekly Study Challenges for current student
    week_start = datetime.combine(date.today() - timedelta(days=6), time.min, tzinfo=timezone.utc)
    weekly_focus_mins = (
        db.session.query(func.coalesce(func.sum(FocusSession.duration_minutes), 0))
        .filter(
            FocusSession.user_id == current_user.id,
            FocusSession.completed.is_(True),
            FocusSession.completed_at >= week_start,
        )
        .scalar()
        or 0
    )
    weekly_quizzes = TestAttempt.query.filter(
        TestAttempt.user_id == current_user.id,
        TestAttempt.category != "In Progress",
        TestAttempt.created_at >= week_start,
    ).count()
    weekly_cards = Flashcard.query.filter(
        Flashcard.user_id == current_user.id,
        Flashcard.last_reviewed_at >= week_start,
    ).count()
    streak_now = current_user.streak_count or 0

    challenges = [
        {
            "icon": "🔥",
            "title": "7-Day Streak Club",
            "current": min(streak_now, 7),
            "target": 7,
            "unit": "days",
            "pct": min(100, round((streak_now / 7) * 100)),
            "done": streak_now >= 7,
        },
        {
            "icon": "🎯",
            "title": "5-Hour Focus Sprint",
            "current": round(weekly_focus_mins / 60, 1),
            "target": 5,
            "unit": "hrs",
            "pct": min(100, round((weekly_focus_mins / 300) * 100)),
            "done": weekly_focus_mins >= 300,
        },
        {
            "icon": "⚡",
            "title": "Quiz Warrior",
            "current": min(weekly_quizzes, 3),
            "target": 3,
            "unit": "quizzes",
            "pct": min(100, round((weekly_quizzes / 3) * 100)),
            "done": weekly_quizzes >= 3,
        },
        {
            "icon": "🗂️",
            "title": "Flashcard Finisher",
            "current": min(weekly_cards, 10),
            "target": 10,
            "unit": "cards",
            "pct": min(100, round((weekly_cards / 10) * 100)),
            "done": weekly_cards >= 10,
        },
    ]

    return render_template(
        "leaderboard.html",
        podium=podium,
        top_rows=top_rows,
        my_entry=my_entry,
        total_students=len(board),
        challenges=challenges,
    )
