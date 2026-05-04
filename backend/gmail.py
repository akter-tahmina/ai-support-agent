"""
gmail.py
Gmail API integration for production use.
Handles OAuth2 token refresh, reading emails via Pub/Sub push, and saving drafts.

Setup:
  1. Create a Google Cloud project at https://console.cloud.google.com
  2. Enable the Gmail API
  3. Create OAuth2 credentials (Desktop App or Web App)
  4. Download credentials.json and place it in the backend/ directory
  5. Run once interactively to generate token.json:
       python gmail.py --setup
  6. Set up Pub/Sub:
       gcloud pubsub topics create gmail-support-push
       gcloud pubsub subscriptions create gmail-sub \
         --topic=gmail-support-push \
         --push-endpoint=https://your-server.com/gmail/webhook
  7. Subscribe your inbox:
       python gmail.py --watch
"""

import base64
import email as email_lib
import json
import os
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.modify",
]

CREDENTIALS_FILE = Path(__file__).parent / "credentials.json"
TOKEN_FILE       = Path(__file__).parent / "token.json"


# ── Auth ──────────────────────────────────────────────────────────────────────

def get_gmail_service():
    """Return an authenticated Gmail API service object."""
    creds = None

    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDENTIALS_FILE.exists():
                raise FileNotFoundError(
                    f"credentials.json not found at {CREDENTIALS_FILE}.\n"
                    "Download it from Google Cloud Console → APIs & Services → Credentials."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)

        TOKEN_FILE.write_text(creds.to_json())

    return build("gmail", "v1", credentials=creds)


# ── Fetch email ───────────────────────────────────────────────────────────────

def fetch_email(message_id: str, service=None) -> dict:
    """
    Fetch a full email by Gmail message ID.
    Returns a dict compatible with the pipeline email format.
    """
    if service is None:
        service = get_gmail_service()

    msg = service.users().messages().get(
        userId="me", id=message_id, format="full"
    ).execute()

    headers = {
        h["name"].lower(): h["value"]
        for h in msg["payload"]["headers"]
    }

    from_raw = headers.get("from", "")
    # Parse "Name <email>" format
    if "<" in from_raw:
        from_name, from_email = from_raw.split("<", 1)
        from_name  = from_name.strip().strip('"')
        from_email = from_email.rstrip(">").strip()
    else:
        from_name  = from_raw
        from_email = from_raw

    body = _extract_body(msg["payload"])

    return {
        "message_id": msg["id"],
        "thread_id":  msg["threadId"],
        "from_name":  from_name,
        "from_email": from_email,
        "subject":    headers.get("subject", "(no subject)"),
        "body":       body,
    }


def _extract_body(payload: dict) -> str:
    """Recursively extract plain text body from Gmail message payload."""
    mime_type = payload.get("mimeType", "")

    if mime_type == "text/plain":
        data = payload.get("body", {}).get("data", "")
        if data:
            return base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")

    for part in payload.get("parts", []):
        text = _extract_body(part)
        if text:
            return text

    return ""


# ── Save draft ────────────────────────────────────────────────────────────────

def save_draft(original_email: dict, draft_body: str, service=None) -> str:
    """
    Save a reply draft to Gmail, threaded to the original email.
    Returns the Gmail draft ID.
    """
    if service is None:
        service = get_gmail_service()

    subject = original_email["subject"]
    if not subject.startswith("Re:"):
        subject = f"Re: {subject}"

    # Build RFC 2822 message
    msg = email_lib.message.EmailMessage()
    msg["To"]         = f"{original_email['from_name']} <{original_email['from_email']}>"
    msg["Subject"]    = subject
    msg["In-Reply-To"] = original_email.get("message_id", "")
    msg["References"]  = original_email.get("message_id", "")
    msg.set_content(draft_body)

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")

    draft = service.users().drafts().create(
        userId="me",
        body={
            "message": {
                "raw":      raw,
                "threadId": original_email.get("thread_id", ""),
            }
        },
    ).execute()

    return draft["id"]


# ── Gmail Watch (Pub/Sub) ─────────────────────────────────────────────────────

def setup_watch(topic_name: str, service=None) -> dict:
    """
    Subscribe the inbox to Pub/Sub push notifications.
    Call this once during setup, and again every ~7 days to renew.

    topic_name: 'projects/my-project/topics/gmail-support-push'
    """
    if service is None:
        service = get_gmail_service()

    result = service.users().watch(
        userId="me",
        body={"topicName": topic_name, "labelIds": ["INBOX"]},
    ).execute()

    print(f"Watch set up. historyId={result['historyId']}, expires={result['expiration']}")
    return result


def parse_pubsub_notification(pubsub_body: dict) -> str:
    """
    Parse a Pub/Sub push notification body to get the Gmail historyId.
    Use with gmail.users.history.list() to find new message IDs.
    """
    data = base64.b64decode(pubsub_body["message"]["data"]).decode("utf-8")
    return json.loads(data)["historyId"]


def get_new_message_ids(history_id: str, service=None) -> list[str]:
    """
    Return message IDs of emails received since history_id.
    Call after parsing a Pub/Sub notification.
    """
    if service is None:
        service = get_gmail_service()

    try:
        history = service.users().history().list(
            userId="me",
            startHistoryId=history_id,
            historyTypes=["messageAdded"],
            labelId="INBOX",
        ).execute()
    except Exception:
        return []

    message_ids = []
    for record in history.get("history", []):
        for added in record.get("messagesAdded", []):
            message_ids.append(added["message"]["id"])

    return message_ids


# ── CLI helpers ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    if "--setup" in sys.argv:
        print("Authenticating with Gmail...")
        get_gmail_service()
        print(f"Done. Token saved to {TOKEN_FILE}")

    elif "--watch" in sys.argv:
        topic = os.getenv("PUBSUB_TOPIC")
        if not topic:
            print("Set PUBSUB_TOPIC env var first, e.g.:")
            print("  export PUBSUB_TOPIC=projects/my-project/topics/gmail-support-push")
            sys.exit(1)
        setup_watch(topic)

    else:
        print("Usage:")
        print("  python gmail.py --setup   # Authenticate and save token")
        print("  python gmail.py --watch   # Subscribe inbox to Pub/Sub")
