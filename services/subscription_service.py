from datetime import datetime, timedelta, timezone
import json
import re
from urllib.parse import urlencode

from extensions import db
from models import PaymentTransaction, SubscriptionPlan, UserSubscription


DEFAULT_PLANS = [
    {
        "code": "free",
        "name": "Free",
        "price": 0,
        "billing_interval": "forever",
        "duration_days": 0,
        "features": [
            "Basic dashboard",
            "Up to 3 subjects",
            "Limited study planner",
            "Basic notes & to-do",
            "Limited AI quizzes (5/day)",
            "Basic progress tracking",
        ],
    },
    {
        "code": "monthly",
        "name": "Monthly Premium",
        "price": 120,
        "billing_interval": "month",
        "duration_days": 30,
        "features": [
            "Unlimited subjects & topics",
            "AI Quiz & Weak Topic Analysis",
            "Advanced Analytics",
            "Unlimited Focus Mode",
            "PDF Reports",
            "Priority AI Support (Depali AI)",
        ],
    },
    {
        "code": "yearly",
        "name": "Yearly Premium",
        "price": 600,
        "billing_interval": "year",
        "duration_days": 365,
        "features": [
            "Everything in Monthly Premium",
            "AI Study Plan Generator",
            "Unlimited AI Quizzes",
            "Detailed PDF Reports & Invoices",
            "Advanced Insights",
            "Early Access to New Features",
        ],
    },
]

FREE_MAX_SUBJECTS = 3
FREE_DAILY_AI_QUIZZES = 5


def utcnow():
    return datetime.now(timezone.utc)


def _as_utc(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def ensure_default_plans():
    changed = False
    for spec in DEFAULT_PLANS:
        plan = SubscriptionPlan.query.filter_by(code=spec["code"]).first()
        if not plan:
            plan = SubscriptionPlan(
                code=spec["code"],
                name=spec["name"],
                price=spec["price"],
                billing_interval=spec["billing_interval"],
                duration_days=spec["duration_days"],
                features_json=json.dumps(spec["features"]),
                is_active=True,
            )
            db.session.add(plan)
            changed = True
        else:
            if (
                plan.price != spec["price"]
                or plan.duration_days != spec["duration_days"]
                or plan.billing_interval != spec["billing_interval"]
                or plan.name != spec["name"]
            ):
                plan.name = spec["name"]
                plan.price = spec["price"]
                plan.billing_interval = spec["billing_interval"]
                plan.duration_days = spec["duration_days"]
                plan.features_json = json.dumps(spec["features"])
                changed = True
    if changed:
        db.session.commit()


def is_admin_user(config, user):
    if not user or not getattr(user, "is_authenticated", False):
        return False
    admin_email = (config.get("ADMIN_EMAIL") or "").strip().lower()
    if admin_email:
        return (user.email or "").strip().lower() == admin_email
    return user.id == 1


def build_upi_intent(config, plan, note_suffix=""):
    upi_id = (config.get("UPI_ID") or "studysphere@upi").strip()
    payee_name = (config.get("UPI_PAYEE_NAME") or "StudySphere").strip()
    note = f"StudySphere {plan.name}"
    if note_suffix:
        note = f"{note} ({note_suffix})"
    params = urlencode({
        "pa": upi_id,
        "pn": payee_name,
        "am": f"{int(plan.price):.2f}",
        "cu": "INR",
        "tn": note[:60],
    })
    return f"upi://pay?{params}"


def normalize_utr(raw_utr):
    return re.sub(r"[\s\-]+", "", str(raw_utr or "")).upper()


def is_valid_utr(utr):
    cleaned = normalize_utr(utr)
    if not re.fullmatch(r"[A-Z0-9]{12,22}", cleaned):
        return False
    digit_count = sum(ch.isdigit() for ch in cleaned)
    return digit_count >= 10


def get_user_subscription_state(user_id):
    """Return authoritative server-side subscription state, auto-expiring overdue plans."""
    now = utcnow()
    active_sub = (
        UserSubscription.query.filter_by(user_id=user_id, status="ACTIVE")
        .order_by(UserSubscription.expires_at.desc(), UserSubscription.id.desc())
        .first()
    )
    if active_sub and active_sub.expires_at and _as_utc(active_sub.expires_at) <= now:
        active_sub.status = "EXPIRED"
        db.session.commit()
        active_sub = None

    if active_sub and active_sub.plan:
        expires = _as_utc(active_sub.expires_at)
        days_left = max(0, (expires - now).days) if expires else 0
        return {
            "status": "ACTIVE",
            "plan_code": active_sub.plan.code,
            "plan_name": active_sub.plan.name,
            "price": active_sub.plan.price,
            "billing_interval": active_sub.plan.billing_interval,
            "is_premium": active_sub.plan.code in ("monthly", "yearly"),
            "is_yearly": active_sub.plan.code == "yearly",
            "starts_at": _as_utc(active_sub.starts_at),
            "expires_at": expires,
            "days_remaining": days_left,
            "subscription": active_sub,
            "max_subjects": None,
            "daily_ai_quizzes": None,
        }

    latest_sub = (
        UserSubscription.query.filter_by(user_id=user_id)
        .order_by(UserSubscription.id.desc())
        .first()
    )
    display_status = (
        latest_sub.status
        if latest_sub and latest_sub.status in ("EXPIRED", "CANCELLED", "PAYMENT_FAILED", "REFUNDED", "PENDING")
        else "FREE"
    )
    return {
        "status": display_status,
        "plan_code": "free",
        "plan_name": "Free",
        "price": 0,
        "billing_interval": "forever",
        "is_premium": False,
        "is_yearly": False,
        "starts_at": None,
        "expires_at": _as_utc(latest_sub.expires_at) if latest_sub else None,
        "days_remaining": 0,
        "subscription": latest_sub,
        "max_subjects": FREE_MAX_SUBJECTS,
        "daily_ai_quizzes": FREE_DAILY_AI_QUIZZES,
    }


def submit_upi_utr_payment(user, plan, raw_utr, payer_upi=""):
    """Record a UPI payment with UTR number for verification."""
    if not plan or plan.code not in ("monthly", "yearly") or plan.price <= 0:
        return False, "Select a valid paid plan (Monthly or Yearly).", None

    clean_utr = normalize_utr(raw_utr)
    if not is_valid_utr(clean_utr):
        return False, "Please enter a valid 12-digit UPI UTR / Reference number.", None

    duplicate = PaymentTransaction.query.filter_by(gateway_payment_id=clean_utr).first()
    if duplicate:
        return False, "This UTR number has already been submitted.", None

    now = utcnow()
    order_ref = f"SS-UPI-{user.id}-{int(now.timestamp())}"

    sub = UserSubscription(
        user_id=user.id,
        plan_id=plan.id,
        status="PENDING",
        payment_id=clean_utr,
    )
    db.session.add(sub)
    db.session.flush()

    note = f"Payer UPI: {payer_upi.strip()[:80]}" if (payer_upi or "").strip() else "Awaiting UTR verification"
    tx = PaymentTransaction(
        user_id=user.id,
        subscription_id=sub.id,
        gateway="upi",
        gateway_order_id=order_ref,
        gateway_payment_id=clean_utr,
        amount=plan.price,
        currency="INR",
        status="PENDING",
        failure_reason=note,
    )
    db.session.add(tx)
    db.session.commit()
    return True, f"UTR {clean_utr} submitted for {plan.name} (₹{plan.price}). Verification pending.", tx


def verify_upi_transaction(tx_id, approve=True, reason=""):
    """Admin verification: approve and activate plan, or reject invalid UTR."""
    tx = db.session.get(PaymentTransaction, tx_id)
    if not tx:
        return False, "Transaction not found.", None

    if approve:
        if tx.status == "PAID":
            return True, "Transaction already verified.", tx.subscription
        sub = tx.subscription
        plan = sub.plan if sub else SubscriptionPlan.query.filter_by(price=tx.amount).first()
        if not sub or not plan:
            return False, "Associated subscription plan not found.", None

        now = utcnow()
        UserSubscription.query.filter(
            UserSubscription.user_id == tx.user_id,
            UserSubscription.status == "ACTIVE",
            UserSubscription.id != sub.id,
        ).update({"status": "CANCELLED"})

        sub.status = "ACTIVE"
        sub.starts_at = now
        sub.expires_at = now + timedelta(days=plan.duration_days or 30)
        sub.payment_id = tx.gateway_payment_id

        tx.status = "PAID"
        tx.verified_at = now
        tx.failure_reason = ""
        db.session.commit()
        return True, f"UTR {tx.gateway_payment_id} verified! {plan.name} activated until {sub.expires_at.strftime('%d %b %Y')}.", sub

    if tx.status == "PAID":
        return False, "Cannot reject an already verified payment.", tx.subscription

    tx.status = "FAILED"
    tx.failure_reason = (reason or "UTR could not be verified").strip()[:255]
    if tx.subscription and tx.subscription.status == "PENDING":
        tx.subscription.status = "PAYMENT_FAILED"
    db.session.commit()
    return True, f"UTR {tx.gateway_payment_id} marked as rejected.", tx.subscription
