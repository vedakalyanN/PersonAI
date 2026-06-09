"""
Gmail Tool — Phase 3

OAuth2 authentication — no password stored.
Capabilities:
  - Search inbox
  - Read emails
  - Draft and send
  - Reply in your voice (via CommunicationAgent)
  - Auto-triage (archive, flag, queue)
"""

import os
import base64
import json
from pathlib import Path
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime


CREDENTIALS_PATH = Path.home() / ".jarvis" / "gmail_credentials.json"
TOKEN_PATH       = Path.home() / ".jarvis" / "gmail_token.json"

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",
]


class GmailTool:
    def __init__(self):
        self._service = None
        self._connected = False

    def connect(self) -> bool:
        """OAuth2 flow. Run once — token persists."""
        if not CREDENTIALS_PATH.exists():
            print(
                "[gmail] No credentials found.\n"
                "  1. Go to console.cloud.google.com\n"
                "  2. Create OAuth2 credentials\n"
                f"  3. Save as: {CREDENTIALS_PATH}"
            )
            return False

        try:
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from google.auth.transport.requests import Request
            from googleapiclient.discovery import build

            creds = None
            if TOKEN_PATH.exists():
                creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)

            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                else:
                    flow = InstalledAppFlow.from_client_secrets_file(
                        str(CREDENTIALS_PATH), SCOPES
                    )
                    creds = flow.run_local_server(port=0)
                TOKEN_PATH.write_text(creds.to_json())

            self._service = build("gmail", "v1", credentials=creds)
            self._connected = True
            print("[gmail] Connected.")
            return True

        except Exception as e:
            print(f"[gmail] Connection failed: {e}")
            return False

    @property
    def connected(self) -> bool:
        return self._connected and self._service is not None

    def search(self, query: str, max_results: int = 10) -> list[dict]:
        """Search Gmail inbox."""
        if not self.connected:
            return [{"error": "Gmail not connected. Run gmail.connect() first."}]
        try:
            results = self._service.users().messages().list(
                userId="me", q=query, maxResults=max_results
            ).execute()

            messages = results.get("messages", [])
            emails = []
            for msg in messages[:5]:  # detail first 5
                detail = self._get_email_detail(msg["id"])
                if detail:
                    emails.append(detail)
            return emails

        except Exception as e:
            return [{"error": str(e)}]

    def get_recent(self, count: int = 5) -> list[dict]:
        """Get recent emails."""
        return self.search("in:inbox", max_results=count)

    def send(self, to: str, subject: str, body: str,
             from_name: str = "Jarvis") -> dict:
        """Send an email."""
        if not self.connected:
            return {"error": "Gmail not connected"}
        try:
            msg             = MIMEMultipart()
            msg["To"]       = to
            msg["Subject"]  = subject
            msg.attach(MIMEText(body, "plain"))

            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
            sent = self._service.users().messages().send(
                userId="me", body={"raw": raw}
            ).execute()
            return {"sent": True, "id": sent["id"], "to": to, "subject": subject}

        except Exception as e:
            return {"error": str(e)}

    def reply(self, message_id: str, body: str) -> dict:
        """Reply to an email."""
        if not self.connected:
            return {"error": "Gmail not connected"}
        try:
            original = self._service.users().messages().get(
                userId="me", id=message_id, format="metadata"
            ).execute()

            headers = {h["name"]: h["value"] for h in original["payload"]["headers"]}
            reply_to = headers.get("From", "")
            subject  = headers.get("Subject", "")
            thread_id = original.get("threadId")

            if not subject.startswith("Re:"):
                subject = f"Re: {subject}"

            msg              = MIMEText(body, "plain")
            msg["To"]        = reply_to
            msg["Subject"]   = subject
            msg["In-Reply-To"] = message_id
            msg["References"]  = message_id

            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
            sent = self._service.users().messages().send(
                userId="me",
                body={"raw": raw, "threadId": thread_id}
            ).execute()
            return {"replied": True, "id": sent["id"]}

        except Exception as e:
            return {"error": str(e)}

    def triage(self, message_id: str, action: str) -> dict:
        """
        Triage actions: archive, flag, read, unread, trash.
        Jarvis uses this for inbox automation.
        """
        if not self.connected:
            return {"error": "Gmail not connected"}

        action_map = {
            "archive":  ([], ["INBOX"]),
            "flag":     (["STARRED"], []),
            "read":     ([], ["UNREAD"]),
            "unread":   (["UNREAD"], []),
            "trash":    (["TRASH"], ["INBOX"]),
        }

        if action not in action_map:
            return {"error": f"Unknown action: {action}"}

        add_labels, remove_labels = action_map[action]
        try:
            self._service.users().messages().modify(
                userId="me",
                id=message_id,
                body={"addLabelIds": add_labels, "removeLabelIds": remove_labels}
            ).execute()
            return {"success": True, "action": action, "id": message_id}
        except Exception as e:
            return {"error": str(e)}

    def _get_email_detail(self, message_id: str) -> dict:
        try:
            msg = self._service.users().messages().get(
                userId="me", id=message_id, format="metadata"
            ).execute()

            headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
            snippet = msg.get("snippet", "")

            return {
                "id":      message_id,
                "from":    headers.get("From", ""),
                "subject": headers.get("Subject", ""),
                "date":    headers.get("Date", ""),
                "snippet": snippet[:200],
            }
        except Exception:
            return None

    def format_for_brief(self, emails: list[dict]) -> str:
        """Format emails for morning brief."""
        if not emails:
            return "Inbox clear."
        lines = []
        for e in emails[:5]:
            sender  = e.get("from", "").split("<")[0].strip()
            subject = e.get("subject", "No subject")
            snippet = e.get("snippet", "")[:80]
            lines.append(f"• {sender}: {subject}\n  {snippet}")
        return "\n".join(lines)
