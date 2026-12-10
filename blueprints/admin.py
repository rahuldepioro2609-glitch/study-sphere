from datetime import datetime, timedelta, timezone
import hmac

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from sqlalchemy import func

from common import commit_changes, parse_date
from extensions import db
from models import (
    CouponCode,
    FeatureUsage,
    PaymentTransaction,
    ReferralLog,
    Subject,
    SubscriptionPlan,
    SupportTicket,
    User,
    UserSubscription,
)
from services.ai_engine import AI_ASSISTANTS
from services.mailer import send_subscription_status_email
from services.subscription_service import (
    FREE_FEATURE_TRY_LIMIT,
    PRO_FEATURES,
    ensure_default_plans,
    get_user_subscription_state,
    verify_upi_transaction,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _is_ceo_admin_logged_in():
    return bool(session.get("ceo_admin_authenticated"))


def _require_ceo_admin_post():
    if not _is_ceo_admin_logged_in():
        abort(403, description="Admin login required.")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if _is_ceo_admin_logged_in():
        return redirect(url_for("admin.index"))

    if request.method == "POST":
        entered_email = (request.form.get("email") or "").strip().lower()
        entered_password = (request.form.get("password") or "").strip()

        expected_email = (current_app.config.get("ADMIN_EMAIL") or "").strip().lower()
        expected_password = (current_app.config.get("ADMIN_PASSWORD") or "").strip()

        if not expected_email or not expected_password:
            flash("Admin credentials are not configured on the server.", "error")
            return render_template("admin_login.html"), 500

        email_ok = hmac.compare_digest(entered_email, expected_email)
        password_ok = hmac.compare_digest(entered_password, expected_password)
        if email_ok and password_ok:
            session["ceo_admin_authenticated"] = True
            session["ceo_admin_email"] = expected_email
            flash("Welcome back, Admin! Admin dashboard unlocked.", "success")
            return redirect(url_for("admin.index"))

        flash("Invalid admin email or password.", "error")
        return render_template("admin_login.html", entered_email=entered_email), 401

    return render_template("admin_login.html")


@bp.post("/logout")
def logout():
    session.pop("ceo_admin_authenticated", None)
    session.pop("ceo_admin_email", None)
    flash("Signed out of Admin panel.", "success")
    return redirect(url_for("admin.login"))


@bp.get("/")
def index():
    if not _is_ceo_admin_logged_in():
        return redirect(url_for("admin.login"))

    ensure_default_plans()

    now = datetime.now(timezone.utc)
    total_users = User.query.count()

    # Active paid subscriptions
    active_subs = (
        UserSubscription.query.join(SubscriptionPlan)
        .filter(
            UserSubscription.status == "ACTIVE",
            SubscriptionPlan.price > 0,
        )
        .all()
    )
    active_pro_user_ids = set()
    estimated_mrr = 0
    for sub in active_subs:
        exp = sub.expires_at
        if exp and exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp and exp < now:
            continue
        active_pro_user_ids.add(sub.user_id)
        if sub.plan.code == "yearly":
            estimated_mrr += round(sub.plan.price / 12)
        else:
            estimated_mrr += sub.plan.price

    active_pro_count = len(active_pro_user_ids)
    conversion_rate = round((active_pro_count / total_users) * 100, 1) if total_users else 0.0

    paid_txs = PaymentTransaction.query.filter_by(status="PAID").all()
    total_revenue = sum(tx.amount for tx in paid_txs)

    pending_rows = (
        PaymentTransaction.query.filter_by(gateway="upi", status="PENDING")
        .order_by(PaymentTransaction.created_at.asc())
        .limit(50)
        .all()
    )
    pending_user_ids = {row.user_id for row in pending_rows}
    pending_users = {u.id: u for u in User.query.filter(User.id.in_(pending_user_ids)).all()} if pending_user_ids else {}
    pending_verifications = []
    for row in pending_rows:
        u = pending_users.get(row.user_id)
        plan_name = row.subscription.plan.name if row.subscription and row.subscription.plan else "Premium"
        pending_verifications.append({
            "tx": row,
            "user_name": u.name if u else f"User #{row.user_id}",
            "user_email": u.email if u else "",
            "plan_name": plan_name,
        })

    # AI Mentor popularity
    mentor_counts_raw = dict(
        db.session.query(User.preferred_assistant, func.count(User.id))
        .group_by(User.preferred_assistant)
        .all()
    )
    mentor_stats = []
    for m in AI_ASSISTANTS:
        cnt = mentor_counts_raw.get(m["key"], 0)
        pct = round((cnt / total_users) * 100, 1) if total_users else 0.0
        mentor_stats.append({
            "name": m["name"],
            "role": m["role"],
            "avatar": m["avatar"],
            "accent": m["accent"],
            "count": cnt,
            "pct": pct,
        })

    # Upgrade demand funnel: how many users hit the 2-use soft limit per Pro feature
    limit_hits_raw = dict(
        db.session.query(FeatureUsage.feature_key, func.count(FeatureUsage.id))
        .filter(FeatureUsage.usage_count >= FREE_FEATURE_TRY_LIMIT)
        .group_by(FeatureUsage.feature_key)
        .all()
    )
    feature_demand = [
        {
            "key": key,
            "label": label,
            "hits": limit_hits_raw.get(key, 0),
        }
        for key, label in PRO_FEATURES.items()
    ]
    feature_demand.sort(key=lambda x: x["hits"], reverse=True)

    # Recent users table
    recent_users_raw = User.query.order_by(User.created_at.desc()).limit(30).all()
    subject_counts = dict(
        db.session.query(Subject.user_id, func.count(Subject.id))
        .group_by(Subject.user_id)
        .all()
    )
    users_list = []
    for u in recent_users_raw:
        st = get_user_subscription_state(u.id)
        users_list.append({
            "user": u,
            "is_premium": st["is_premium"],
            "plan_name": st["plan_name"],
            "days_remaining": st["days_remaining"],
            "subjects_count": subject_counts.get(u.id, 0),
        })

    # Support tickets & Coupon codes & Referrals
    tickets = (
        SupportTicket.query.order_by(SupportTicket.created_at.desc())
        .limit(15)
        .all()
    )
    open_tickets = SupportTicket.query.filter_by(status="Open").count()
    coupons = CouponCode.query.order_by(CouponCode.created_at.desc()).limit(30).all()
    total_referrals = ReferralLog.query.count()

    return render_template(
        "admin.html",
        admin_email=session.get("ceo_admin_email") or current_app.config.get("ADMIN_EMAIL", ""),
        kpis={
            "total_users": total_users,
            "active_pro": active_pro_count,
            "pending_utrs": len(pending_verifications),
            "total_revenue": total_revenue,
            "estimated_mrr": estimated_mrr,
            "conversion_rate": conversion_rate,
            "open_tickets": open_tickets,
            "total_referrals": total_referrals,
        },
        pending_verifications=pending_verifications,
        mentor_stats=mentor_stats,
        feature_demand=feature_demand,
        users_list=users_list,
        tickets=tickets,
        coupons=coupons,
    )


@bp.post("/verify/<int:tx_id>")
def verify_utr(tx_id):
    _require_ceo_admin_post()
    action = (request.form.get("action") or "approve").strip().lower()
    reason = (request.form.get("reason") or "").strip()
    approved = action != "reject"
    ok, message, _sub = verify_upi_transaction(tx_id, approve=approved, reason=reason)
    if ok:
        tx = db.session.get(PaymentTransaction, tx_id)
        commit_changes(user_id=tx.user_id if tx else None)
        if tx:
            student = db.session.get(User, tx.user_id)
            plan_name = tx.subscription.plan.name if tx.subscription and tx.subscription.plan else "StudySphere Pro"
            if student:
                send_subscription_status_email(
                    current_app._get_current_object(),
                    user_name=student.name,
                    user_email=student.email,
                    plan_name=plan_name,
                    amount=tx.amount,
                    utr_number=tx.gateway_payment_id or "",
                    approved=approved,
                    reason=reason,
                )
    flash(message, "success" if ok else "error")
    return redirect(url_for("admin.index"))


@bp.post("/users/<int:user_id>/pro-toggle")
def toggle_user_pro(user_id):
    _require_ceo_admin_post()
    ensure_default_plans()
    target = db.session.get(User, user_id)
    if not target:
        abort(404)

    action = (request.form.get("action") or "grant").strip().lower()
    if action == "revoke":
        active_subs = UserSubscription.query.filter_by(user_id=target.id, status="ACTIVE").all()
        for sub in active_subs:
            sub.status = "CANCELLED"
        commit_changes(user_id=target.id)
        flash(f"Revoked Pro access for {target.name}.", "success")
    else:
        plan = SubscriptionPlan.query.filter_by(code="monthly").first()
        if not plan:
            flash("Monthly plan not found.", "error")
            return redirect(url_for("admin.index"))
        now = datetime.now(timezone.utc)
        for sub in UserSubscription.query.filter_by(user_id=target.id, status="ACTIVE").all():
            sub.status = "EXPIRED"
        granted = UserSubscription(
            user_id=target.id,
            plan_id=plan.id,
            status="ACTIVE",
            starts_at=now,
            expires_at=now + timedelta(days=30),
            payment_id="ADMIN-GRANT",
        )
        db.session.add(granted)
        commit_changes(user_id=target.id)
        flash(f"Granted 30-day Pro access to {target.name}.", "success")

    return redirect(url_for("admin.index"))


@bp.post("/tickets/<int:ticket_id>/resolve")
def resolve_ticket(ticket_id):
    _require_ceo_admin_post()
    ticket = db.session.get(SupportTicket, ticket_id)
    if not ticket:
        abort(404)
    ticket.status = "Resolved"
    commit_changes(user_id=ticket.user_id)
    flash(f"Support ticket #{ticket.id} marked as Resolved.", "success")
    return redirect(url_for("admin.index"))


@bp.post("/coupons/create")
def create_coupon():
    _require_ceo_admin_post()
    code = "".join((request.form.get("code") or "").split()).upper()
    discount_type = (request.form.get("discount_type") or "percent").strip().lower()
    applicable_plan = (request.form.get("applicable_plan") or "all").strip().lower()
    try:
        discount_value = int(request.form.get("discount_value") or 0)
        max_uses = max(0, int(request.form.get("max_uses") or 0))
    except ValueError:
        flash("Enter valid numeric values for discount and max uses.", "error")
        return redirect(url_for("admin.index"))
    expires_raw = (request.form.get("expires_at") or "").strip()
    expires_at = None
    if expires_raw:
        try:
            expires_at = parse_date(expires_raw, "Expiry date", required=False)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("admin.index"))

    if len(code) < 3 or len(code) > 32 or not code.isalnum():
        flash("Coupon code must be 3–32 alphanumeric characters (e.g. EXAM20).", "error")
        return redirect(url_for("admin.index"))
    if discount_type not in ("percent", "flat"):
        discount_type = "percent"
    if applicable_plan not in ("all", "monthly", "yearly"):
        applicable_plan = "all"
    if discount_value <= 0 or (discount_type == "percent" and discount_value > 90):
        flash("Enter a valid discount (1–90% for percent, or >0 for flat INR).", "error")
        return redirect(url_for("admin.index"))
    if CouponCode.query.filter_by(code=code).first():
        flash(f"Coupon code {code} already exists.", "error")
        return redirect(url_for("admin.index"))

    coupon = CouponCode(
        code=code,
        discount_type=discount_type,
        discount_value=discount_value,
        applicable_plan=applicable_plan,
        max_uses=max_uses,
        expires_at=expires_at,
        is_active=True,
    )
    db.session.add(coupon)
    commit_changes()
    flash(f"Promo coupon {code} created!", "success")
    return redirect(url_for("admin.index"))


@bp.post("/coupons/<int:coupon_id>/toggle")
def toggle_coupon(coupon_id):
    _require_ceo_admin_post()
    coupon = db.session.get(CouponCode, coupon_id)
    if not coupon:
        abort(404)
    coupon.is_active = not coupon.is_active
    commit_changes()
    state = "activated" if coupon.is_active else "paused"
    flash(f"Coupon {coupon.code} {state}.", "success")
    return redirect(url_for("admin.index"))


@bp.post("/coupons/<int:coupon_id>/delete")
def delete_coupon(coupon_id):
    _require_ceo_admin_post()
    coupon = db.session.get(CouponCode, coupon_id)
    if not coupon:
        abort(404)
    code = coupon.code
    db.session.delete(coupon)
    commit_changes()
    flash(f"Coupon {code} deleted.", "success")
    return redirect(url_for("admin.index"))
