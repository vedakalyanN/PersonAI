"""
Clone Layer — Phase 4

Builds a model of how YOU think and decide over time.
Not mimicking — actually learning your judgment.

Three components:
  1. DecisionLogger   — logs every choice + reasoning
  2. VoiceModel       — learns your communication style
  3. CloneAgent       — drafts/decides AS you after enough data

After 90 days: "draft this as I would write it" actually works.
After 1 year: Jarvis predicts your decision before you make it.
"""

import json
import sqlite3
import anthropic
from datetime import datetime
from pathlib import Path
from memory.store import MemoryStore


CLONE_DB = Path.home() / ".jarvis" / "clone.db"


class DecisionLogger:
    """Logs every decision with context and reasoning."""

    def __init__(self):
        CLONE_DB.parent.mkdir(exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(CLONE_DB) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS decisions (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    context   TEXT,
                    options   TEXT,
                    choice    TEXT,
                    reasoning TEXT,
                    outcome   TEXT DEFAULT '',
                    domain    TEXT DEFAULT 'general',
                    timestamp TEXT
                );
                CREATE TABLE IF NOT EXISTS voice_samples (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    input     TEXT,
                    output    TEXT,
                    approved  INTEGER DEFAULT 0,
                    timestamp TEXT
                );
                CREATE TABLE IF NOT EXISTS patterns (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    pattern   TEXT,
                    frequency INTEGER DEFAULT 1,
                    domain    TEXT,
                    last_seen TEXT
                );
            """)

    def log(self, context: str, choice: str,
            reasoning: str = "", domain: str = "general",
            options: list = None) -> int:
        with sqlite3.connect(CLONE_DB) as conn:
            cur = conn.execute("""
                INSERT INTO decisions (context, options, choice, reasoning, domain, timestamp)
                VALUES (?,?,?,?,?,?)
            """, (context, json.dumps(options or []), choice,
                  reasoning, domain, datetime.now().isoformat()))
            return cur.lastrowid

    def update_outcome(self, decision_id: int, outcome: str):
        with sqlite3.connect(CLONE_DB) as conn:
            conn.execute("UPDATE decisions SET outcome=? WHERE id=?",
                         (outcome, decision_id))

    def get_patterns(self, domain: str = None, limit: int = 10) -> list:
        with sqlite3.connect(CLONE_DB) as conn:
            if domain:
                rows = conn.execute(
                    "SELECT context, choice, reasoning FROM decisions WHERE domain=? ORDER BY id DESC LIMIT ?",
                    (domain, limit)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT context, choice, reasoning FROM decisions ORDER BY id DESC LIMIT ?",
                    (limit,)
                ).fetchall()
        return [{"context": r[0], "choice": r[1], "reasoning": r[2]} for r in rows]

    def stats(self) -> dict:
        with sqlite3.connect(CLONE_DB) as conn:
            total     = conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
            samples   = conn.execute("SELECT COUNT(*) FROM voice_samples").fetchone()[0]
            approved  = conn.execute("SELECT COUNT(*) FROM voice_samples WHERE approved=1").fetchone()[0]
        return {"decisions": total, "voice_samples": samples, "approved_samples": approved}


class VoiceModel:
    """Learns your communication style from approved drafts."""

    def __init__(self):
        CLONE_DB.parent.mkdir(exist_ok=True)
        DecisionLogger()._init_db()  # ensure tables exist

    def log_sample(self, input_context: str, output_draft: str, approved: bool = False):
        with sqlite3.connect(CLONE_DB) as conn:
            conn.execute(
                "INSERT INTO voice_samples (input, output, approved, timestamp) VALUES (?,?,?,?)",
                (input_context, output_draft, int(approved), datetime.now().isoformat())
            )

    def approve_sample(self, sample_id: int):
        with sqlite3.connect(CLONE_DB) as conn:
            conn.execute("UPDATE voice_samples SET approved=1 WHERE id=?", (sample_id,))

    def get_approved_samples(self, limit: int = 10) -> list:
        with sqlite3.connect(CLONE_DB) as conn:
            rows = conn.execute(
                "SELECT input, output FROM voice_samples WHERE approved=1 ORDER BY id DESC LIMIT ?",
                (limit,)
            ).fetchall()
        return [{"input": r[0], "output": r[1]} for r in rows]

    def build_voice_context(self) -> str:
        """Build style context from approved samples."""
        samples = self.get_approved_samples(limit=8)
        if not samples:
            return ""
        examples = "\n".join(
            f"Situation: {s['input'][:100]}\nThey wrote: {s['output'][:150]}\n"
            for s in samples
        )
        return f"Examples of how this person actually writes:\n{examples}"


class CloneAgent:
    """
    Drafts and decides AS the user.
    Requires enough logged data to be accurate.
    Minimum: 20 decisions + 10 approved voice samples.
    """
    MIN_DECISIONS = 20
    MIN_SAMPLES   = 10

    def __init__(self, memory: MemoryStore, personal, decision_logger: DecisionLogger,
                 voice_model: VoiceModel):
        self.memory    = memory
        self.personal  = personal
        self.decisions = decision_logger
        self.voice     = voice_model
        self.client    = anthropic.Anthropic()

    def is_ready(self) -> bool:
        stats = self.decisions.stats()
        return (stats["decisions"] >= self.MIN_DECISIONS and
                stats["approved_samples"] >= self.MIN_SAMPLES)

    def readiness_message(self) -> str:
        stats = self.decisions.stats()
        d_remaining = max(0, self.MIN_DECISIONS - stats["decisions"])
        s_remaining = max(0, self.MIN_SAMPLES   - stats["approved_samples"])
        if self.is_ready():
            return "Clone layer active. I can draft and decide as you."
        parts = []
        if d_remaining > 0:
            parts.append(f"{d_remaining} more decisions to log")
        if s_remaining > 0:
            parts.append(f"{s_remaining} more approved drafts needed")
        return f"Clone layer building: {', '.join(parts)}."

    async def draft_as_user(self, context: str) -> str:
        """Draft a message/response exactly as the user would write it."""
        voice_ctx  = self.voice.build_voice_context()
        patterns   = self.decisions.get_patterns(limit=5)
        pattern_ctx = "\n".join(
            f"- When {p['context'][:60]}, they chose: {p['choice'][:60]}"
            for p in patterns
        ) if patterns else ""

        system = f"""{self.personal.get_system_prompt()}

YOU ARE NOW WRITING AS {self.personal.get_name().upper()}, NOT AS AN AI.

Their communication patterns:
{pattern_ctx}

{voice_ctx}

Write EXACTLY as they would. Same vocabulary. Same sentence length.
Same level of formality. Do not sound like an AI assistant."""

        msg = self.client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=600,
            system=system,
            messages=[{"role": "user", "content": f"Draft as me: {context}"}],
        )
        draft = msg.content[0].text

        # Log for voice model improvement
        self.voice.log_sample(context, draft, approved=False)
        return draft

    async def predict_decision(self, context: str, options: list) -> dict:
        """Predict what the user would decide given options."""
        patterns = self.decisions.get_patterns(limit=10)
        pattern_str = "\n".join(
            f"- Context: {p['context'][:80]} → Chose: {p['choice'][:60]}"
            for p in patterns
        )

        system = f"""{self.personal.get_system_prompt()}

Based on this person's decision history:
{pattern_str}

Predict what they would choose. Explain briefly why."""

        msg = self.client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=300,
            system=system,
            messages=[{"role": "user", "content":
                f"What would I choose?\nSituation: {context}\nOptions: {', '.join(options)}"}],
        )
        return {"prediction": msg.content[0].text, "based_on": len(patterns), "options": options}
