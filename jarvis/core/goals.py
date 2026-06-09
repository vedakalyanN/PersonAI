"""
Goals Engine — Long-term Personal Intelligence

Jarvis tracks goals across time.
Not just what you asked today — what you've been working toward for months.

Three layers:
  EXPLICIT goals    — you stated them ("I want to get a FAANG PM role")
  INFERRED goals    — extracted from patterns ("you keep asking about system design")
  BACKGROUND goals  — slow-moving life goals ("financial independence", "health")

Every week Jarvis checks: are your actions aligned with your goals?
Every month: how have your goals evolved?
Every year: what did you accomplish vs what you wanted?

This is what turns a memory system into a life OS.
"""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
import anthropic
from memory.store import MemoryStore, Memory, MemoryExpert


GOALS_DB = Path.home() / ".jarvis" / "goals.db"


class GoalsEngine:

    def __init__(self, memory: MemoryStore, personal):
        self.memory   = memory
        self.personal = personal
        self.client   = anthropic.Anthropic()
        GOALS_DB.parent.mkdir(exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(GOALS_DB) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS goals (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal        TEXT NOT NULL,
                    type        TEXT DEFAULT 'explicit',
                    domain      TEXT DEFAULT 'general',
                    status      TEXT DEFAULT 'active',
                    progress    REAL DEFAULT 0.0,
                    created_at  TEXT,
                    updated_at  TEXT,
                    target_date TEXT,
                    evidence    TEXT DEFAULT '[]'
                );
                CREATE TABLE IF NOT EXISTS goal_checks (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal_id   INTEGER,
                    note      TEXT,
                    aligned   INTEGER DEFAULT 1,
                    timestamp TEXT
                );
            """)

    # ── Goal management ───────────────────────────────────────────────────────

    def add_goal(self, goal: str, goal_type: str = "explicit",
                 domain: str = "general", target_date: str = "") -> int:
        with sqlite3.connect(GOALS_DB) as conn:
            cur = conn.execute("""
                INSERT INTO goals (goal, type, domain, status, created_at, updated_at, target_date)
                VALUES (?,?,?,?,?,?,?)
            """, (goal, goal_type, domain, "active",
                  datetime.now().isoformat(), datetime.now().isoformat(), target_date))
            goal_id = cur.lastrowid

        # Store as peak memory — goals are important
        self.memory.remember(Memory(
            content=f"Goal set: {goal}",
            expert=MemoryExpert.PEAK,
            emotional_weight=0.8, domain_overlap=0.9,
            person_importance=1.0, novelty_score=0.9,
        ))
        return goal_id

    def update_progress(self, goal_id: int, progress: float, note: str = ""):
        with sqlite3.connect(GOALS_DB) as conn:
            conn.execute(
                "UPDATE goals SET progress=?, updated_at=? WHERE id=?",
                (progress, datetime.now().isoformat(), goal_id)
            )
            if note:
                conn.execute(
                    "INSERT INTO goal_checks (goal_id, note, timestamp) VALUES (?,?,?)",
                    (goal_id, note, datetime.now().isoformat())
                )

    def complete_goal(self, goal_id: int):
        with sqlite3.connect(GOALS_DB) as conn:
            conn.execute(
                "UPDATE goals SET status='completed', progress=1.0, updated_at=? WHERE id=?",
                (datetime.now().isoformat(), goal_id)
            )

    def get_active(self) -> list[dict]:
        with sqlite3.connect(GOALS_DB) as conn:
            rows = conn.execute("""
                SELECT id, goal, type, domain, progress, created_at, target_date
                FROM goals WHERE status='active'
                ORDER BY created_at DESC
            """).fetchall()
        return [{"id":r[0],"goal":r[1],"type":r[2],"domain":r[3],
                 "progress":r[4],"created_at":r[5],"target_date":r[6]}
                for r in rows]

    # ── Inference ─────────────────────────────────────────────────────────────

    async def infer_from_conversation(self, recent_queries: list[str]) -> list[str]:
        """
        Look at recent queries and infer implicit goals.
        "You've asked about system design 8 times this month —
         are you preparing for something specific?"
        """
        if len(recent_queries) < 5:
            return []

        profile  = self.personal.get_identity_vector()
        queries  = "\n".join(f"- {q}" for q in recent_queries[-20:])

        try:
            msg = self.client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=200,
                messages=[{"role": "user", "content":
                    f"Person: {profile.get('name')}, {profile.get('role')}\n"
                    f"Recent questions they've been asking:\n{queries}\n\n"
                    f"What goals are implied by this pattern? List 1-3 specific goals.\n"
                    f"Reply as JSON array: [\"goal1\", \"goal2\"]"
                }]
            )
            raw = msg.content[0].text.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1].lstrip("json").strip()
            inferred = json.loads(raw)
            return inferred if isinstance(inferred, list) else []
        except Exception:
            return []

    # ── Alignment checking ────────────────────────────────────────────────────

    async def check_alignment(self, query: str) -> Optional[str]:
        """
        Check if current action aligns with stated goals.
        Only surfaces if significant misalignment detected.
        Returns alignment note or None.
        """
        goals = self.get_active()
        if not goals:
            return None

        goal_text = "\n".join(f"- {g['goal']} ({g['domain']})" for g in goals[:5])

        try:
            msg = self.client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=100,
                messages=[{"role": "user", "content":
                    f"Person's active goals:\n{goal_text}\n\n"
                    f"They just asked: {query}\n\n"
                    f"Is this significantly misaligned with their goals? "
                    f"Reply as JSON: {{\"misaligned\": true/false, \"note\": \"one sentence or empty\"}}"
                }]
            )
            raw = msg.content[0].text.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1].lstrip("json").strip()
            d = json.loads(raw)
            if d.get("misaligned") and d.get("note"):
                return d["note"]
        except Exception:
            pass
        return None

    # ── Weekly reflection ─────────────────────────────────────────────────────

    async def weekly_reflection(self) -> str:
        """
        Weekly goal check — called by scheduler.
        What progress was made? What was neglected?
        """
        goals = self.get_active()
        if not goals:
            return "No active goals to reflect on."

        goal_summary = "\n".join(
            f"- {g['goal']}: {int(g['progress']*100)}% progress, "
            f"started {g['created_at'][:10]}"
            for g in goals
        )

        profile = self.personal.get_identity_vector()

        try:
            msg = self.client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=300,
                messages=[{"role": "user", "content":
                    f"Weekly goal reflection for {profile.get('name')}.\n\n"
                    f"Active goals:\n{goal_summary}\n\n"
                    f"Write a brief, honest 3-sentence reflection. "
                    f"What's on track? What needs attention? One specific action for next week."
                }]
            )
            reflection = msg.content[0].text.strip()

            # Store as peak memory
            self.memory.remember(Memory(
                content=f"Weekly reflection: {reflection[:150]}",
                expert=MemoryExpert.PEAK,
                emotional_weight=0.75, domain_overlap=0.9,
                novelty_score=0.8, person_importance=1.0,
            ))
            return reflection
        except Exception:
            return "Weekly reflection unavailable."

    def summary(self) -> str:
        goals = self.get_active()
        if not goals:
            return "No active goals. Say 'I want to...' to set one."
        lines = [f"• {g['goal']} — {int(g['progress']*100)}%" for g in goals[:5]]
        return "Active goals:\n" + "\n".join(lines)
