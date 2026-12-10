from datetime import date

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from common import commit_changes
from extensions import db
from models import PaymentTransaction, StudyPlan, SupportTicket, TestAttempt, TopicMastery
from services.subscription_service import get_user_subscription_state

bp = Blueprint("settings", __name__)


def build_user_notifications(user):
    if not getattr(user, "notifications_enabled", True):
        return []
    items = []
    today = date.today()
    today_plans = (
        StudyPlan.query.filter_by(user_id=user.id, scheduled_date=today, status="Pending")
        .order_by(StudyPlan.start_time.asc())
        .limit(3)
        .all()
    )
    for p in today_plans:
        items.append({
            "type": "session",
            "title": f"Upcoming study session: {p.title}",
            "detail": f"{p.duration_hours:g}h · {p.priority} priority",
            "url": url_for("planner.index", period="Daily"),
        })

    weak_topics = (
        TopicMastery.query.filter_by(user_id=user.id, status="Weak")
        .order_by(TopicMastery.accuracy.asc())
        .limit(2)
        .all()
    )
    for w in weak_topics:
        items.append({
            "type": "weak",
            "title": f"Revise weak topic: {w.topic_name}",
            "detail": f"{w.subject_name} · {w.accuracy:.0f}% accuracy",
            "url": url_for("ai_test.index"),
        })

    sub_state = get_user_subscription_state(user.id)
    if sub_state["is_premium"] and sub_state["days_remaining"] <= 5:
        items.append({
            "type": "subscription",
            "title": f"{sub_state['plan_name']} expires in {sub_state['days_remaining']} day(s)",
            "detail": "Renew early to keep unlimited AI quizzes and subjects.",
            "url": url_for("subscription.index"),
        })
    elif sub_state["status"] == "PAYMENT_FAILED":
        items.append({
            "type": "payment",
            "title": "Recent payment could not be verified",
            "detail": "Review your transaction history or retry checkout.",
            "url": url_for("subscription.index"),
        })

    latest_quiz = (
        TestAttempt.query.filter(
            TestAttempt.user_id == user.id,
            TestAttempt.category != "In Progress",
        )
        .order_by(TestAttempt.created_at.desc())
        .first()
    )
    if latest_quiz:
        items.append({
            "type": "quiz",
            "title": f"Last quiz: {latest_quiz.subject_name} ({latest_quiz.percentage:.0f}%)",
            "detail": f"{latest_quiz.correct_count}/{latest_quiz.total_questions} correct · {latest_quiz.category}",
            "url": url_for("ai_test.view_attempt", attempt_id=latest_quiz.id),
        })

    if user.streak_count > 0:
        items.append({
            "type": "streak",
            "title": f"{user.streak_count}-day study streak active",
            "detail": "Complete a focus session today to keep your streak alive.",
            "url": url_for("focus.index"),
        })
    return items[:6]


@bp.route("/settings", methods=["GET", "POST"])
@login_required
def index():
    if request.method == "POST":
        action = request.form.get("action", "preferences")
        if action == "password":
            current_pw = request.form.get("current_password", "")
            new_pw = request.form.get("new_password", "")
            confirm_pw = request.form.get("confirm_password", "")
            if not current_user.check_password(current_pw):
                flash("Current password is incorrect.", "error")
            elif len(new_pw) < 8:
                flash("New password must be at least 8 characters.", "error")
            elif new_pw != confirm_pw:
                flash("New password and confirmation do not match.", "error")
            else:
                current_user.set_password(new_pw)
                commit_changes()
                flash("Password updated securely.", "success")
            return redirect(url_for("settings.index"))

        current_user.college = request.form.get("college", "").strip()[:160]
        current_user.branch = request.form.get("branch", "").strip()[:120]
        current_user.course = (request.form.get("course", "").strip() or current_user.course)[:120]
        current_user.semester = (request.form.get("semester", "").strip() or current_user.semester)[:40]
        current_user.notifications_enabled = request.form.get("notifications_enabled") == "on"
        current_user.email_login_alerts = request.form.get("email_login_alerts") == "on"
        current_user.privacy_hide_email = request.form.get("privacy_hide_email") == "on"
        commit_changes()
        flash("Settings saved.", "success")
        return redirect(url_for("settings.index"))

    sub_state = get_user_subscription_state(current_user.id)
    return render_template("settings.html", sub_state=sub_state)


@bp.route("/support", methods=["GET", "POST"])
@login_required
def support():
    if request.method == "POST":
        category = request.form.get("category", "General").strip()[:40]
        subject = request.form.get("subject", "").strip()[:160]
        message = request.form.get("message", "").strip()[:2000]
        if len(subject) < 3 or len(message) < 10:
            flash("Please enter a subject and at least 10 characters describing your issue.", "error")
        else:
            db.session.add(SupportTicket(
                user_id=current_user.id,
                category=category,
                subject=subject,
                message=message,
                status="Open",
            ))
            commit_changes()
            flash("Support request submitted. Our team will respond shortly.", "success")
            return redirect(url_for("settings.support"))

    tickets = (
        SupportTicket.query.filter_by(user_id=current_user.id)
        .order_by(SupportTicket.created_at.desc())
        .limit(10)
        .all()
    )
    sub_state = get_user_subscription_state(current_user.id)
    return render_template("support.html", tickets=tickets, sub_state=sub_state)


@bp.get("/notifications")
@login_required
def notifications():
    items = build_user_notifications(current_user)
    return jsonify({"count": len(items), "items": items})
