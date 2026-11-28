"""
alerts/email_sender.py
======================
Simple SMTP email sender used for transactional emails (e.g. the
password-reset code flow in auth.py).

SETUP:
  Add SMTP credentials to your .env. For Gmail, create an "App Password"
  (https://myaccount.google.com/apppasswords) — your normal login password
  will not work with SMTP.

    SMTP_HOST=smtp.gmail.com
    SMTP_PORT=587
    SMTP_USER=you@gmail.com
    SMTP_PASSWORD=your_16_char_app_password
    SMTP_FROM="Beat the ASPP <you@gmail.com>"   # optional, defaults to SMTP_USER

If SMTP is not configured, emails are written to a local file under
data/dev_emails/ and printed to the server console so development flows still
work without a mail server.
"""

import os
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path


_DEV_EMAIL_DIR = Path("data") / "dev_emails"


def _smtp_config() -> dict | None:
    """Return SMTP settings from env, or None if not fully configured."""
    host = (os.getenv("SMTP_HOST") or "").strip()
    user = (os.getenv("SMTP_USER") or "").strip()
    password = (os.getenv("SMTP_PASSWORD") or "").strip()
    if not (host and user and password):
        return None
    return {
        "host": host,
        "port": int((os.getenv("SMTP_PORT") or "587").strip() or 587),
        "user": user,
        "password": password,
        "from_addr": (os.getenv("SMTP_FROM") or "").strip() or user,
    }


def is_configured() -> bool:
    """True if SMTP credentials are available."""
    return _smtp_config() is not None


def _save_dev_email(to_addr: str, subject: str, body: str) -> str:
    """
    Write the email to a local file and print it. Returns the file path.

    Falls back to the temp dir when the project directory is read-only,
    which is the case inside a Vercel Function. Note that this fallback
    is for local development only: a file nobody can read is not
    delivery, so callers must treat "dev_file" as undelivered when
    running in the cloud.
    """
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_to = to_addr.replace("@", "_at_").replace("/", "_")
    contents = f"To: {to_addr}\nSubject: {subject}\n\n{body}\n"

    try:
        _DEV_EMAIL_DIR.mkdir(parents=True, exist_ok=True)
        path = _DEV_EMAIL_DIR / f"{ts}-{safe_to}.txt"
        path.write_text(contents, encoding="utf-8")
    except OSError:
        import tempfile

        path = Path(tempfile.gettempdir()) / f"aspp-email-{ts}-{safe_to}.txt"
        path.write_text(contents, encoding="utf-8")
    print("\n" + "=" * 60)
    print("[email_sender] SMTP not configured — email saved locally:")
    print(f"  {path}")
    print(contents)
    print("=" * 60 + "\n")
    return str(path)


def send_email(to_addr: str, subject: str, body: str) -> dict:
    """
    Send a plain-text email.

    Returns a status dict:
      {"sent": True, "transport": "smtp"}
      {"sent": True, "transport": "dev_file", "path": "..."}
      {"sent": False, "error": "..."}
    """
    cfg = _smtp_config()

    # No SMTP configured → fall back to a local dev file.
    if cfg is None:
        try:
            path = _save_dev_email(to_addr, subject, body)
            return {"sent": True, "transport": "dev_file", "path": path}
        except Exception as e:  # pragma: no cover - filesystem errors
            return {"sent": False, "error": f"could not write dev email: {e}"}

    msg = EmailMessage()
    msg["From"] = cfg["from_addr"]
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        context = ssl.create_default_context()
        with smtplib.SMTP(cfg["host"], cfg["port"], timeout=20) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(cfg["user"], cfg["password"])
            server.send_message(msg)
        return {"sent": True, "transport": "smtp"}
    except Exception as e:
        return {"sent": False, "error": str(e)}
