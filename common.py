from datetime import date, datetime, time
from functools import wraps

from flask import abort, flash, redirect, request, session, url_for
from flask_login import current_user, login_required

from extensions import cache, db
from models import Subject, StudyPlan, Topic


def csrf_token():
    if "csrf_token" not in session:
        import secrets
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def require_csrf():
    token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if not token or token != session.get("csrf_token"):
        abort(400, description="Invalid or missing CSRF token.")


def invalidate_user_cache(user_id):
    from blueprints.analytics import analytics_data
    from blueprints.dashboard import dashboard_data
    from blueprints.planner import plan_summary
    cache.delete_memoized(dashboard_data, user_id)
    cache.delete_memoized(analytics_data, user_id)
    cache.delete_memoized(plan_summary, user_id)


def owned_subject(subject_id):
    return Subject.query.filter_by(id=subject_id, user_id=current_user.id).first_or_404()


def owned_topic(topic_id):
    return Topic.query.filter_by(id=topic_id, user_id=current_user.id).first_or_404()


def owned_plan(plan_id):
    return StudyPlan.query.filter_by(id=plan_id, user_id=current_user.id).first_or_404()


def parse_date(value, field_name, optional=False):
    if optional and not value:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} must be a valid date.")


def parse_time(value):
    if not value:
        return None
    try:
        return time.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("Start time must be valid.")


def parse_float(value, field_name, minimum=None, maximum=None):
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} must be a number.")
    if minimum is not None and result < minimum:
        raise ValueError(f"{field_name} must be at least {minimum}.")
    if maximum is not None and result > maximum:
        raise ValueError(f"{field_name} must be no more than {maximum}.")
    return result


def parse_int(value, field_name, minimum=None, maximum=None):
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} must be a whole number.")
    if minimum is not None and result < minimum:
        raise ValueError(f"{field_name} must be at least {minimum}.")
    if maximum is not None and result > maximum:
        raise ValueError(f"{field_name} must be no more than {maximum}.")
    return result


def commit_changes(user_id=None):
    db.session.commit()
    target_id = user_id if user_id is not None else (
        current_user.id if getattr(current_user, "is_authenticated", False) else None
    )
    if target_id is not None:
        invalidate_user_cache(target_id)


def safe_form(action):
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapped(*args, **kwargs):
            require_csrf()
            try:
                return fn(*args, **kwargs)
            except ValueError as exc:
                db.session.rollback()
                flash(str(exc), "error")
                return redirect(request.referrer or url_for(action))
        return wrapped
    return decorator

