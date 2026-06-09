"""
Google Calendar Tool — Phase 3

OAuth2 — same credentials as Gmail.
Capabilities:
  - Read upcoming events
  - Create events
  - Find free slots
  - Morning brief integration
  - Block time for priorities
"""

from pathlib import Path
from datetime import datetime, timedelta
import json


CREDENTIALS_PATH = Path.home() / ".jarvis" / "gmail_credentials.json"
TOKEN_PATH       = Path.home() / ".jarvis" / "calendar_token.json"

SCOPES = ["https://www.googleapis.com/auth/calendar"]


class CalendarTool:
    def __init__(self):
        self._service   = None
        self._connected = False

    def connect(self) -> bool:
        if not CREDENTIALS_PATH.exists():
            print(
                "[calendar] No credentials.\n"
                f"  Save OAuth2 credentials as: {CREDENTIALS_PATH}"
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

            self._service   = build("calendar", "v3", credentials=creds)
            self._connected = True
            print("[calendar] Connected.")
            return True

        except Exception as e:
            print(f"[calendar] Connection failed: {e}")
            return False

    @property
    def connected(self) -> bool:
        return self._connected and self._service is not None

    def get_today(self) -> list[dict]:
        """Get today's events."""
        now   = datetime.utcnow()
        end   = now.replace(hour=23, minute=59, second=59)
        return self._get_events(now, end)

    def get_upcoming(self, days: int = 7) -> list[dict]:
        """Get events for the next N days."""
        now = datetime.utcnow()
        end = now + timedelta(days=days)
        return self._get_events(now, end)

    def create_event(self, title: str, start: datetime,
                     duration_mins: int = 60,
                     description: str = "",
                     attendees: list = None) -> dict:
        """Create a calendar event."""
        if not self.connected:
            return {"error": "Calendar not connected"}

        end = start + timedelta(minutes=duration_mins)
        event = {
            "summary":     title,
            "description": description,
            "start": {
                "dateTime": start.isoformat(),
                "timeZone": "America/New_York",
            },
            "end": {
                "dateTime": end.isoformat(),
                "timeZone": "America/New_York",
            },
        }
        if attendees:
            event["attendees"] = [{"email": a} for a in attendees]

        try:
            created = self._service.events().insert(
                calendarId="primary", body=event
            ).execute()
            return {
                "created": True,
                "id": created["id"],
                "title": title,
                "start": start.isoformat(),
            }
        except Exception as e:
            return {"error": str(e)}

    def find_free_slot(self, duration_mins: int = 60,
                       within_days: int = 3) -> dict:
        """Find next free slot in calendar."""
        events = self.get_upcoming(days=within_days)
        now    = datetime.utcnow()
        cursor = now

        # Simple greedy search — find first gap
        busy = sorted(
            [(e["start_dt"], e["end_dt"]) for e in events if "start_dt" in e],
            key=lambda x: x[0]
        )

        for start_busy, end_busy in busy:
            gap = (start_busy - cursor).total_seconds() / 60
            if gap >= duration_mins:
                return {"slot_start": cursor.isoformat(), "duration": duration_mins}
            cursor = max(cursor, end_busy)

        return {"slot_start": cursor.isoformat(), "duration": duration_mins}

    def block_time(self, title: str, duration_mins: int = 60) -> dict:
        """Find free slot and block it."""
        slot = self.find_free_slot(duration_mins)
        if "error" in slot:
            return slot
        start = datetime.fromisoformat(slot["slot_start"])
        return self.create_event(title, start, duration_mins)

    def format_for_brief(self, events: list[dict]) -> str:
        """Format events for morning brief."""
        if not events:
            return "Calendar clear today."
        lines = []
        for e in events[:5]:
            time_str = e.get("start_time", "")
            title    = e.get("title", "Untitled")
            lines.append(f"• {time_str} — {title}")
        return "\n".join(lines)

    def _get_events(self, start: datetime, end: datetime) -> list[dict]:
        if not self.connected:
            return []
        try:
            result = self._service.events().list(
                calendarId  = "primary",
                timeMin     = start.isoformat() + "Z",
                timeMax     = end.isoformat() + "Z",
                singleEvents= True,
                orderBy     = "startTime",
                maxResults  = 20,
            ).execute()

            events = []
            for item in result.get("items", []):
                start_raw = item["start"].get("dateTime", item["start"].get("date", ""))
                end_raw   = item["end"].get("dateTime",   item["end"].get("date", ""))

                try:
                    start_dt = datetime.fromisoformat(start_raw.replace("Z", "+00:00"))
                    end_dt   = datetime.fromisoformat(end_raw.replace("Z",   "+00:00"))
                    time_str = start_dt.strftime("%I:%M %p")
                except Exception:
                    start_dt = None
                    end_dt   = None
                    time_str = start_raw[:16]

                events.append({
                    "id":         item["id"],
                    "title":      item.get("summary", "Untitled"),
                    "start_time": time_str,
                    "start_dt":   start_dt,
                    "end_dt":     end_dt,
                    "attendees":  [a["email"] for a in item.get("attendees", [])],
                    "description": item.get("description", ""),
                })
            return events

        except Exception as e:
            print(f"[calendar] Error: {e}")
            return []
