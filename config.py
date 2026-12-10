import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent


def _database_uri():
    uri = os.environ.get("STUDYSPHERE_DATABASE_URI") or os.environ.get("DATABASE_URL")
    if uri:
        if uri.startswith("postgres://"):
            uri = uri.replace("postgres://", "postgresql://", 1)
        return uri
    return f"sqlite:///{BASE_DIR / 'instance' / 'studysphere.db'}"


def _default_secret_key():
    env_key = os.environ.get("STUDYSPHERE_SECRET_KEY") or os.environ.get("SECRET_KEY")
    if env_key:
        return env_key
    secret_file = BASE_DIR / "instance" / ".secret_key"
    try:
        secret_file.parent.mkdir(parents=True, exist_ok=True)
        if secret_file.exists():
            saved = secret_file.read_text(encoding="utf-8").strip()
            if saved:
                return saved
        generated = os.urandom(32).hex()
        secret_file.write_text(generated, encoding="utf-8")
        return generated
    except OSError:
        return os.urandom(32)


class Config:
    SECRET_KEY = _default_secret_key()
    SQLALCHEMY_DATABASE_URI = _database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    CACHE_TYPE = "SimpleCache"
    CACHE_DEFAULT_TIMEOUT = 300
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("STUDYSPHERE_SECURE_COOKIES") == "1"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SECURE = os.environ.get("STUDYSPHERE_SECURE_COOKIES") == "1"
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash").strip()
    SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "587") or "587")
    SMTP_USER = os.environ.get("SMTP_USER", "").strip()
    SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "").strip()
    SMTP_FROM = os.environ.get("SMTP_FROM", "").strip()
    SMTP_USE_TLS = os.environ.get("SMTP_USE_TLS", "1").strip() != "0"
    RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "").strip()
    RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "").strip()
    RAZORPAY_WEBHOOK_SECRET = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip()
    RAZORPAY_TEST_MODE = os.environ.get("RAZORPAY_TEST_MODE", "1").strip() != "0"

