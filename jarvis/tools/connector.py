"""
Universal Connector — Dynamic, no hardcoded service list.

User says "connect Notion" or even a service we've never heard of.
Jarvis figures out what to ask for based on the name alone.
Uses LLM to infer connection type for unknown services.

No hardcoded templates required.
"""

import json
import base64
import asyncio
from pathlib import Path
from datetime import datetime
from typing import Optional
import anthropic

CONNECTORS_PATH = Path.home() / ".jarvis" / "connectors.json"
CONNECTORS_PATH.parent.mkdir(exist_ok=True, mode=0o700)

# Only a few well-known ones for instant response — everything else goes to LLM inference
KNOWN_AUTH_TYPES = {
    "notion": "api_key", "openai": "api_key", "anthropic": "api_key",
    "github": "api_key", "telegram": "api_key", "discord": "api_key",
    "asana": "api_key", "airtable": "api_key", "hubspot": "api_key",
    "sendgrid": "api_key", "twilio": "api_key", "pinecone": "api_key",
    "linkedin": "credential", "twitter": "credential", "instagram": "credential",
    "facebook": "credential", "tiktok": "credential", "reddit": "credential",
    "spotify": "oauth", "google": "oauth", "github": "oauth",
    "slack": "bot_token", "zoom": "oauth",
}


class UniversalConnector:
    def __init__(self):
        self._data = self._load()
        self._client = anthropic.Anthropic()

    def _load(self) -> dict:
        if CONNECTORS_PATH.exists():
            try:
                return json.loads(CONNECTORS_PATH.read_text())
            except Exception:
                return {}
        return {}

    def _save(self):
        CONNECTORS_PATH.write_text(json.dumps(self._data, indent=2))
        CONNECTORS_PATH.chmod(0o600)

    def _encode(self, v: str) -> str:
        return base64.b64encode(v.encode()).decode()

    def _decode(self, v: str) -> str:
        try:
            return base64.b64decode(v.encode()).decode()
        except Exception:
            return v

    def is_connect_request(self, text: str) -> bool:
        t = text.lower()
        return any(w in t for w in ["connect", "add", "link", "setup", "integrate", "hook up"])

    def is_disconnect_request(self, text: str) -> bool:
        t = text.lower()
        return any(w in t for w in ["disconnect", "remove", "unlink", "revoke"])

    def extract_service(self, text: str) -> Optional[str]:
        """Extract service name — works for ANY service name, not just known ones."""
        t = text.lower()
        stopwords = {"connect", "add", "link", "setup", "integrate", "hook", "up",
                     "to", "my", "the", "a", "an", "with", "jarvis", "please",
                     "disconnect", "remove", "unlink", "revoke", "i", "want"}
        words = [w.strip(".,?!") for w in t.split() if w.strip(".,?!") not in stopwords and len(w) > 1]
        return words[0] if words else None

    async def infer_auth_type(self, service: str) -> dict:
        """
        Ask Claude what auth type a service uses.
        Works for ANY service — no hardcoded list needed.
        """
        known = KNOWN_AUTH_TYPES.get(service.lower())
        if known:
            return {"type": known, "fields": self._fields_for_type(known, service)}

        try:
            msg = self._client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=200,
                messages=[{"role": "user", "content":
                    f"How does '{service}' authenticate? Reply ONLY as JSON: "
                    f'{"type": "api_key|credential|oauth|bot_token", "fields": ["field1","field2"], "note": "one sentence"}'
                    f". Types: api_key (single key), credential (username+password), oauth (client_id+secret), bot_token (single token)."
                }]
            )
            raw = msg.content[0].text.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1].lstrip("json").strip()
            return json.loads(raw)
        except Exception:
            # Sensible default fallback
            return {"type": "api_key", "fields": ["api_key"],
                    "note": f"Couldn't auto-detect auth for {service} — assuming API key."}

    def _fields_for_type(self, auth_type: str, service: str) -> list:
        return {
            "api_key":   ["api_key"],
            "credential":["username", "password"],
            "oauth":     ["client_id", "client_secret"],
            "bot_token": ["bot_token"],
        }.get(auth_type, ["api_key"])

    def store(self, service: str, credentials: dict,
              auth_type: str = "api_key", allowed_actions: list = None) -> str:
        encoded = {k: self._encode(str(v)) for k, v in credentials.items()}
        self._data[service] = {
            "type": auth_type,
            "credentials": encoded,
            "allowed_actions": allowed_actions or ["all"],
            "connected_at": datetime.now().isoformat(),
            "status": "active",
        }
        self._save()
        return f"Connected to {service}."

    def get(self, service: str) -> Optional[dict]:
        conn = self._data.get(service.lower())
        if not conn:
            return None
        return {
            "type": conn["type"],
            "credentials": {k: self._decode(v) for k, v in conn["credentials"].items()},
            "allowed_actions": conn.get("allowed_actions", ["all"]),
            "status": conn.get("status", "unknown"),
        }

    def get_api_key(self, service: str) -> Optional[str]:
        conn = self.get(service)
        if not conn:
            return None
        creds = conn["credentials"]
        return creds.get("api_key") or creds.get("token") or creds.get("bot_token")

    def is_connected(self, service: str) -> bool:
        s = self._data.get(service.lower(), {})
        return s.get("status") == "active"

    def disconnect(self, service: str) -> str:
        if service.lower() in self._data:
            del self._data[service.lower()]
            self._save()
            return f"Disconnected {service}."
        return f"I don't have {service} connected."

    def list_connected(self) -> list[str]:
        return [s for s, c in self._data.items() if c.get("status") == "active"]

    def status_report(self) -> str:
        connected = self.list_connected()
        if not connected:
            return "Nothing connected yet. Say 'connect Notion' or any service to start."
        return "Connected: " + ", ".join(connected)

    async def test_connection(self, service: str) -> dict:
        conn = self.get(service)
        if not conn:
            return {"ok": False, "error": f"{service} is not connected"}
        # Can't always test without knowing the API — return best-effort
        return {"ok": True, "note": f"{service} credentials are stored. Test by using it."}


class ConnectorConversation:
    """
    Multi-turn conversation for connecting any service.
    Jarvis asks for what it needs, stores when complete.
    Works for services we've never heard of.
    """

    def __init__(self, connector: UniversalConnector):
        self.connector = connector
        self._pending: dict = {}

    async def start(self, service: str) -> str:
        """Begin connect flow — infer what we need first."""
        auth = await self.connector.infer_auth_type(service)
        fields = auth.get("fields", ["api_key"])
        note   = auth.get("note", "")

        self._pending[service] = {
            "type":      auth.get("type", "api_key"),
            "fields":    list(fields),
            "remaining": list(fields),
            "collected": {},
        }

        first_field = fields[0]
        msg = f"To connect {service}, I need your {first_field}."
        if note:
            msg += f" ({note})"
        msg += "\n\nYour credentials stay on your device only — never sent anywhere."
        return msg

    def continue_flow(self, service: str, user_input: str) -> str:
        if service not in self._pending:
            return f"Say 'connect {service}' to start."

        state = self._pending[service]
        remaining = state["remaining"]

        if not remaining:
            return self._finalize(service)

        field = remaining.pop(0)
        state["collected"][field] = user_input.strip()

        if remaining:
            return f"Got it. Now your {remaining[0]}:"
        return self._finalize(service)

    def _finalize(self, service: str) -> str:
        state = self._pending.pop(service)
        self.connector.store(service, state["collected"], state["type"])
        return f"{service} is connected. You can now say things like 'use {service} to...' and I'll handle it."

    def is_pending(self, service: str) -> bool:
        return service in self._pending

    def get_pending_service(self, text: str) -> Optional[str]:
        if len(self._pending) == 1:
            return list(self._pending.keys())[0]
        for s in self._pending:
            if s in text.lower():
                return s
        return None
