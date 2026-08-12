"""
Sends feedback emails via the Gmail API (OAuth2), reusing the same pattern
as the Exly Tech Center project: a one-time OAuth consent gets you a
long-lived refresh token, which is then used to mint short-lived access
tokens on every send -- no password or app-specific SMTP credentials
involved, and (unlike SMTP) this goes over HTTPS, so it isn't affected by
hosts that block outbound SMTP ports the way Render/Railway free tiers do.

Required env vars (all six from your Google Cloud OAuth client + Gmail):
  GOOGLE_CLIENT_ID
  GOOGLE_CLIENT_SECRET
  GOOGLE_REFRESH_TOKEN
  GMAIL_SENDER_EMAIL   -- the Gmail address the refresh token belongs to
  EMAIL_FROM_NAME      -- display name on outgoing mail, e.g. "ClassAI"
  ADMIN_EMAIL          -- where feedback notifications land (your inbox)

If any of these are missing, sending silently no-ops (returns False) and
logs a warning -- feedback is still saved to the database by the caller
either way, so nothing is lost while email isn't configured yet.
"""
import os
import base64
import logging
from email.mime.text import MIMEText
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("classai.email_service")

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
GOOGLE_REFRESH_TOKEN = os.getenv("GOOGLE_REFRESH_TOKEN", "").strip()
GMAIL_SENDER_EMAIL = os.getenv("GMAIL_SENDER_EMAIL", "").strip()
EMAIL_FROM_NAME = os.getenv("EMAIL_FROM_NAME", "ClassAI").strip()
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip()

_REQUIRED = [GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN, GMAIL_SENDER_EMAIL, ADMIN_EMAIL]


def is_configured() -> bool:
    return all(_REQUIRED)


def _get_gmail_service():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    creds = Credentials(
        token=None,
        refresh_token=GOOGLE_REFRESH_TOKEN,
        client_id=GOOGLE_CLIENT_ID,
        client_secret=GOOGLE_CLIENT_SECRET,
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/gmail.send"],
    )
    creds.refresh(Request())  # exchanges the refresh token for a fresh access token
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _send(to_email: str, subject: str, body_text: str) -> bool:
    if not is_configured():
        logger.warning("Email not sent -- Gmail API env vars are not fully configured.")
        return False
    try:
        service = _get_gmail_service()
        message = MIMEText(body_text)
        message["to"] = to_email
        message["from"] = f"{EMAIL_FROM_NAME} <{GMAIL_SENDER_EMAIL}>"
        message["subject"] = subject
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        service.users().messages().send(userId="me", body={"raw": raw}).execute()
        return True
    except Exception as e:
        logger.error("Failed to send email to %s: %s", to_email, e)
        return False


def send_admin_notification(name: str, email: str, message: str) -> bool:
    """Notifies the site owner (ADMIN_EMAIL) that new feedback came in."""
    subject = f"ClassAI feedback from {name or 'anonymous'}"
    body = (
        f"New feedback submitted on ClassAI.\n\n"
        f"Name: {name or '(not given)'}\n"
        f"Reply-to email: {email or '(not given)'}\n\n"
        f"Message:\n{message}"
    )
    return _send(ADMIN_EMAIL, subject, body)


def send_submitter_confirmation(name: str, email: str) -> bool:
    """Lets the person who submitted feedback know it actually went through."""
    if not email:
        return False
    subject = "We got your feedback — thank you!"
    body = (
        f"Hi {name or 'there'},\n\n"
        f"Thanks for taking the time to share feedback on ClassAI — it's been sent "
        f"to the team and will be read.\n\n"
        f"— ClassAI"
    )
    return _send(email, subject, body)
