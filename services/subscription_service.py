import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import urllib.error
import urllib.request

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


def is_razorpay_configured(config):
    return bool(config.get("RAZORPAY_KEY_ID") and config.get("RAZORPAY_KEY_SECRET"))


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
    display_status = latest_sub.status if latest_sub and latest_sub.status in ("EXPIRED", "CANCELLED", "PAYMENT_FAILED", "REFUNDED", "PENDING") else "FREE"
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


def verify_razorpay_signature(order_id, payment_id, signature, secret):
    if not (order_id and payment_id and signature and secret):
        return False
    expected = hmac.new(
        secret.encode("utf-8"),
        f"{order_id}|{payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, str(signature).strip())


def verify_webhook_signature(raw_body, signature_header, webhook_secret):
    if not (raw_body and signature_header and webhook_secret):
        return False
    expected = hmac.new(
        webhook_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, str(signature_header).strip())


def create_razorpay_order(config, user, plan):
    """Create a server-side Razorpay order using authoritative plan pricing."""
    if plan.code not in ("monthly", "yearly") or plan.price <= 0:
        raise ValueError("Only paid plans require checkout.")
    if not is_razorpay_configured(config):
        raise RuntimeError(
            "Razorpay keys are not configured. Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in environment variables."
        )

    key_id = config["RAZORPAY_KEY_ID"]
    key_secret = config["RAZORPAY_KEY_SECRET"]
    amount_paise = int(plan.price) * 100
    receipt = f"ss_{user.id}_{plan.code}_{int(utcnow().timestamp())}"[:40]
    payload = json.dumps({
        "amount": amount_paise,
        "currency": "INR",
        "receipt": receipt,
        "notes": {
            "user_id": str(user.id),
            "plan_code": plan.code,
            "email": user.email,
        },
    }).encode("utf-8")

    auth_token = base64.b64encode(f"{key_id}:{key_secret}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        "https://api.razorpay.com/v1/orders",
        data=payload,
        headers={
            "Authorization": f"Basic {auth_token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            order_data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Razorpay order creation failed ({exc.code}): {body[:160]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Could not reach Razorpay API. Please try again.") from exc

    gateway_order_id = order_data.get("id")
    if not gateway_order_id:
        raise RuntimeError("Invalid response from Razorpay order API.")

    sub = UserSubscription(
        user_id=user.id,
        plan_id=plan.id,
        status="PENDING",
    )
    db.session.add(sub)
    db.session.flush()

    tx = PaymentTransaction(
        user_id=user.id,
        subscription_id=sub.id,
        gateway="razorpay",
        gateway_order_id=gateway_order_id,
        amount=plan.price,
        currency="INR",
        status="PENDING",
    )
    db.session.add(tx)
    db.session.commit()
    return {
        "order_id": gateway_order_id,
        "amount": amount_paise,
        "amount_inr": plan.price,
        "currency": "INR",
        "key_id": key_id,
        "plan_name": plan.name,
        "plan_code": plan.code,
        "billing_interval": plan.billing_interval,
    }


def activate_verified_payment(order_id, payment_id, signature, secret, user_id=None, skip_signature=False):
    """Idempotently verify signature and activate subscription inside a single DB transaction."""
    tx = PaymentTransaction.query.filter_by(gateway_order_id=order_id).first()
    if not tx:
        return False, "Order not found.", None
    if user_id is not None and tx.user_id != user_id:
        return False, "Order does not belong to this account.", None

    # Idempotency guard: already verified & paid
    if tx.status == "PAID":
        return True, "Payment already verified.", tx.subscription

    if not skip_signature:
        if not verify_razorpay_signature(order_id, payment_id, signature, secret):
            tx.status = "FAILED"
            tx.failure_reason = "Invalid payment signature"
            if tx.subscription and tx.subscription.status == "PENDING":
                tx.subscription.status = "PAYMENT_FAILED"
            db.session.commit()
            return False, "Payment signature verification failed.", None

    # Prevent reusing the same payment_id across orders
    existing_pay = PaymentTransaction.query.filter_by(gateway_payment_id=payment_id).first()
    if existing_pay and existing_pay.id != tx.id:
        return False, "Duplicate payment reference.", None

    now = utcnow()
    sub = tx.subscription
    plan = sub.plan if sub else SubscriptionPlan.query.filter_by(price=tx.amount).first()
    if not sub or not plan:
        return False, "Associated subscription plan not found.", None

    # Expire/replace any older active subscription cleanly
    UserSubscription.query.filter(
        UserSubscription.user_id == tx.user_id,
        UserSubscription.status == "ACTIVE",
        UserSubscription.id != sub.id,
    ).update({"status": "CANCELLED"})

    sub.status = "ACTIVE"
    sub.starts_at = now
    sub.expires_at = now + timedelta(days=plan.duration_days or 30)
    sub.payment_id = payment_id

    tx.gateway_payment_id = payment_id
    tx.status = "PAID"
    tx.verified_at = now
    tx.failure_reason = ""
    db.session.commit()
    return True, f"{plan.name} activated until {sub.expires_at.strftime('%d %b %Y')}.", sub


def process_webhook_event(raw_body, signature_header, webhook_secret):
    if not verify_webhook_signature(raw_body, signature_header, webhook_secret):
        return False, "Invalid webhook signature."

    try:
        event = json.loads(raw_body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return False, "Invalid JSON payload."

    event_name = event.get("event", "")
    payment_entity = (event.get("payload") or {}).get("payment", {}).get("entity") or {}
    order_id = payment_entity.get("order_id")
    payment_id = payment_entity.get("id")

    if event_name == "payment.captured" and order_id and payment_id:
        ok, msg, _ = activate_verified_payment(
            order_id=order_id,
            payment_id=payment_id,
            signature="",
            secret="",
            skip_signature=True,
        )
        return ok, msg

    if event_name == "payment.failed" and order_id:
        tx = PaymentTransaction.query.filter_by(gateway_order_id=order_id).first()
        if tx and tx.status != "PAID":
            tx.status = "FAILED"
            tx.failure_reason = str(payment_entity.get("error_description") or "Payment failed")[:255]
            if tx.subscription and tx.subscription.status == "PENDING":
                tx.subscription.status = "PAYMENT_FAILED"
            db.session.commit()
        return True, "Failure recorded."

    if event_name == "refund.processed":
        refund_entity = (event.get("payload") or {}).get("refund", {}).get("entity") or {}
        ref_payment_id = refund_entity.get("payment_id") or payment_id
        if ref_payment_id:
            tx = PaymentTransaction.query.filter_by(gateway_payment_id=ref_payment_id).first()
            if tx:
                tx.status = "REFUNDED"
                if tx.subscription:
                    tx.subscription.status = "REFUNDED"
                db.session.commit()
        return True, "Refund synchronized."

    return True, "Event acknowledged."
