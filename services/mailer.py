from datetime import datetime, timezone
from email.message import EmailMessage
import logging
import smtplib
import ssl
import threading


logger = logging.getLogger(__name__)


def is_smtp_configured(config):
    return bool(config.get("SMTP_USER") and config.get("SMTP_PASSWORD") and config.get("SMTP_HOST"))


def _deliver_email(smtp_cfg, msg):
    host = smtp_cfg["host"]
    port = smtp_cfg["port"]
    user = smtp_cfg["user"]
    password = smtp_cfg["password"]
    use_tls = smtp_cfg["use_tls"]
    try:
        if port == 465:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(host, port, timeout=12, context=context) as server:
                server.login(user, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=12) as server:
                server.ehlo()
                if use_tls:
                    context = ssl.create_default_context()
                    server.starttls(context=context)
                    server.ehlo()
                server.login(user, password)
                server.send_message(msg)
    except Exception as exc:  # pragma: no cover - external SMTP network error
        logger.warning("StudySphere email delivery skipped/failed: %s", exc)


def send_login_email(app, user_name, user_email, ip_address="", user_agent="", is_welcome=False):
    """Send a welcome or login notification email asynchronously in a background thread."""
    if app.config.get("TESTING"):
        return False
    if not is_smtp_configured(app.config):
        return False

    smtp_cfg = {
        "host": app.config["SMTP_HOST"],
        "port": int(app.config.get("SMTP_PORT", 587)),
        "user": app.config["SMTP_USER"],
        "password": app.config["SMTP_PASSWORD"],
        "use_tls": bool(app.config.get("SMTP_USE_TLS", True)),
    }
    sender = app.config.get("SMTP_FROM") or f"StudySphere <{smtp_cfg['user']}>"
    timestamp = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    device_text = (user_agent or "Web browser")[:140]
    ip_text = ip_address or "Unknown"

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = user_email
    if is_welcome:
        msg["Subject"] = "Welcome to StudySphere — Your Account Is Ready"
        plain = (
            f"Hi {user_name},\n\n"
            "Welcome to StudySphere! Your account has been created and you are now signed in.\n\n"
            f"Time: {timestamp}\n"
            f"Device: {device_text}\n"
            f"IP Address: {ip_text}\n\n"
            "Start by adding your subjects, importing your syllabus, and taking an AI topic quiz.\n\n"
            "— StudySphere Team"
        )
        heading = "Welcome to StudySphere!"
        intro = "Your account has been created and you're signed in. You can now organize your syllabus, run AI topic quizzes, and track weak topics."
    else:
        msg["Subject"] = "New Sign-In to Your StudySphere Account"
        plain = (
            f"Hi {user_name},\n\n"
            "We noticed a new sign-in to your StudySphere account.\n\n"
            f"Time: {timestamp}\n"
            f"Device: {device_text}\n"
            f"IP Address: {ip_text}\n\n"
            "If this was you, you can safely ignore this email. You can manage login email alerts anytime from your Profile page.\n\n"
            "— StudySphere Team"
        )
        heading = "New sign-in to StudySphere"
        intro = "A new sign-in was recorded on your StudySphere account. If this was you, no action is needed."

    html = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 560px; margin: 0 auto; padding: 24px; color: #1e293b;">
      <div style="background: linear-gradient(135deg, #4f46e5, #7c3aed); color: #ffffff; padding: 20px 24px; border-radius: 14px 14px 0 0;">
        <div style="font-size: 13px; letter-spacing: 0.08em; text-transform: uppercase; opacity: 0.9;">StudySphere</div>
        <h2 style="margin: 6px 0 0; font-size: 20px;">{heading}</h2>
      </div>
      <div style="background: #ffffff; border: 1px solid #e2e8f0; border-top: none; padding: 22px 24px; border-radius: 0 0 14px 14px;">
        <p style="margin: 0 0 14px;">Hi <strong>{user_name}</strong>,</p>
        <p style="margin: 0 0 18px; line-height: 1.55;">{intro}</p>
        <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px 16px; font-size: 13px; line-height: 1.7;">
          <div><strong>Time:</strong> {timestamp}</div>
          <div><strong>Device:</strong> {device_text}</div>
          <div><strong>IP Address:</strong> {ip_text}</div>
        </div>
        <p style="margin: 18px 0 0; font-size: 12px; color: #64748b;">
          You can toggle login email alerts anytime in StudySphere &rarr; Profile.
        </p>
      </div>
    </div>
    """
    msg.set_content(plain)
    msg.add_alternative(html, subtype="html")

    thread = threading.Thread(target=_deliver_email, args=(smtp_cfg, msg), daemon=True)
    thread.start()
    return True


def send_subscription_status_email(
    app,
    user_name,
    user_email,
    plan_name,
    amount,
    utr_number,
    approved=True,
    reason="",
):
    """Notify student asynchronously when their UPI UTR payment is approved or rejected."""
    if app.config.get("TESTING"):
        return False
    if not is_smtp_configured(app.config):
        return False

    smtp_cfg = {
        "host": app.config["SMTP_HOST"],
        "port": int(app.config.get("SMTP_PORT", 587)),
        "user": app.config["SMTP_USER"],
        "password": app.config["SMTP_PASSWORD"],
        "use_tls": bool(app.config.get("SMTP_USE_TLS", True)),
    }
    sender = app.config.get("SMTP_FROM") or f"StudySphere <{smtp_cfg['user']}>"
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = user_email

    if approved:
        msg["Subject"] = f"StudySphere Pro Activated — {plan_name}"
        heading = "Your StudySphere Pro Is Live!"
        intro = (
            f"Your UPI payment of INR {amount} (UTR: {utr_number}) has been verified. "
            "Unlimited AI Mentors, AI Quizzes, Smart Planner, PDF Reports, and Syllabus Import are now unlocked."
        )
        plain = (
            f"Hi {user_name},\n\n{intro}\n\n"
            f"Plan: {plan_name}\nAmount: INR {amount}\nUTR: {utr_number}\n\n"
            "— StudySphere Team"
        )
    else:
        detail = reason or "UTR could not be matched with our UPI statement."
        msg["Subject"] = "StudySphere UPI Verification Update"
        heading = "UPI Payment Needs Attention"
        intro = (
            f"We could not verify your UPI UTR {utr_number} for {plan_name} (INR {amount}). "
            f"Reason: {detail} Please re-check your 12-digit UTR or contact Help & Support."
        )
        plain = (
            f"Hi {user_name},\n\n{intro}\n\n"
            "— StudySphere Team"
        )

    html = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 560px; margin: 0 auto; padding: 24px; color: #1e293b;">
      <div style="background: linear-gradient(135deg, #4f46e5, #7c3aed); color: #ffffff; padding: 20px 24px; border-radius: 14px 14px 0 0;">
        <div style="font-size: 13px; letter-spacing: 0.08em; text-transform: uppercase; opacity: 0.9;">StudySphere Billing</div>
        <h2 style="margin: 6px 0 0; font-size: 20px;">{heading}</h2>
      </div>
      <div style="background: #ffffff; border: 1px solid #e2e8f0; border-top: none; padding: 22px 24px; border-radius: 0 0 14px 14px;">
        <p style="margin: 0 0 14px;">Hi <strong>{user_name}</strong>,</p>
        <p style="margin: 0 0 18px; line-height: 1.55;">{intro}</p>
        <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px 16px; font-size: 13px; line-height: 1.7;">
          <div><strong>Plan:</strong> {plan_name}</div>
          <div><strong>Amount:</strong> INR {amount}</div>
          <div><strong>UPI UTR:</strong> {utr_number}</div>
        </div>
      </div>
    </div>
    """
    msg.set_content(plain)
    msg.add_alternative(html, subtype="html")

    thread = threading.Thread(target=_deliver_email, args=(smtp_cfg, msg), daemon=True)
    thread.start()
    return True
