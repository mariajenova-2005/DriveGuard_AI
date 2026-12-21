"""Emergency notifications: e-mail (any SMTP, e.g. Gmail app-password) and SMS/WhatsApp (Twilio). Configure in .env."""
from __future__ import annotations

import base64
import json
import os
import smtplib
import ssl
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage

try:
    from dotenv import load_dotenv
    from config import ROOT
    load_dotenv(ROOT / ".env")
except Exception:
    pass

E = os.environ.get


def channels() -> dict:
    return {"email": bool(E("SMTP_HOST") and E("SMTP_USER") and E("SMTP_PASS")),
            "sms": bool(E("TWILIO_SID") and E("TWILIO_TOKEN") and E("TWILIO_FROM")),
            "whatsapp": bool(E("TWILIO_SID") and E("TWILIO_TOKEN") and E("TWILIO_WHATSAPP_FROM"))}


def send_email(to: str, subject: str, body: str):
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, E("SMTP_FROM") or E("SMTP_USER"), to
    msg.set_content(body)
    port = int(E("SMTP_PORT", "465"))
    if port == 465:
        with smtplib.SMTP_SSL(E("SMTP_HOST"), port, context=ssl.create_default_context(), timeout=20) as s:
            s.login(E("SMTP_USER"), E("SMTP_PASS")); s.send_message(msg)
    else:
        with smtplib.SMTP(E("SMTP_HOST"), port, timeout=20) as s:
            s.starttls(context=ssl.create_default_context()); s.login(E("SMTP_USER"), E("SMTP_PASS")); s.send_message(msg)


def _twilio(to: str, frm: str, body: str):
    sid = E("TWILIO_SID")
    req = urllib.request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                                 data=urllib.parse.urlencode({"To": to, "From": frm, "Body": body}).encode())
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{E('TWILIO_TOKEN')}".encode()).decode())
    try:
        urllib.request.urlopen(req, timeout=20).read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(json.loads(exc.read().decode() or "{}").get("message", str(exc)))


def send_all(phone: str, email: str, subject: str, long_body: str, short_body: str) -> list[dict]:
    """Try every configured channel; one failure never blocks the others."""
    ch, out, jobs = channels(), [], []
    if email:
        jobs.append(("email", ch["email"], lambda: send_email(email, subject, long_body)))
    if phone:
        jobs.append(("sms", ch["sms"], lambda: _twilio(phone, E("TWILIO_FROM"), short_body)))
        jobs.append(("whatsapp", ch["whatsapp"], lambda: _twilio("whatsapp:" + phone, E("TWILIO_WHATSAPP_FROM"), long_body[:1500])))
    for name, ok, fn in jobs:
        if not ok:
            out.append({"channel": name, "ok": False, "detail": "not configured"}); continue
        try:
            fn(); out.append({"channel": name, "ok": True, "detail": "sent"})
        except Exception as exc:
            out.append({"channel": name, "ok": False, "detail": str(exc)[:200]})
    return out
