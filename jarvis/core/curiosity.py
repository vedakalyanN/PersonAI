"""
Curiosity + Self-Reflection Engine — Phase 5

Curiosity:
  Jarvis notices gaps in what it knows about you.
  Not random questions — targeted gaps that would unlock better service.
  "I've never heard you mention how you prefer to learn new things."
  "You've asked about quantum physics 6 times but never about applications."

Self-Reflection:
  Jarvis evaluates its own performance weekly.
  "I gave generic answers 3 times this week when I had the context to be specific."
  "My consequence engine missed 2 health flags — I need more health profile data."

Together these create an AI that actively improves itself
not just through the teacher loop, but through self-awareness.
"""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
import anthropic
from memory.store import MemoryStore, Memory, MemoryExpert


CURIOSITY_DB = Path.home() / ".jarvis" / "curiosity.db"


class CuriosityEngine:
    """
    Notices gaps in personal knowledge.
    Asks targeted questions to fill them.
    Never asks more than once about the same gap.
    Only asks when it would genuinely improve service.
    """

    # Gaps Jarvis tracks
    KNOWLEDGE_GAPS = [
        ("learning_style",     "How do you prefer to learn new things? (reading, watching, doing)"),
        ("decision_style",     "When you're stuck on a big decision, what helps most?"),
        ("stress_signals",     "How do you usually behave when you're stressed? I want to notice."),
        ("energy_patterns",    "When in the day do you do your best thinking?"),
        ("communication_fear", "Is there anyone in your life you find difficult to communicate with?"),
        ("blind_spots",        "What do people who know you well say you miss or overlook?"),
        ("five_year",          "What does your life look like in 5 years in your ideal version?"),
        ("deal_breakers",      "What are things you absolutely won't compromise on?"),
    ]

    def __init__(self, memory: MemoryStore, personal):
        self.memory   = memory
        self.personal = personal
        CURIOSITY_DB.parent.mkdir(exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(CURIOSITY_DB) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS asked_gaps (
                    gap       TEXT PRIMARY KEY,
                    asked_at  TEXT,
                    answered  INTEGER DEFAULT 0,
                    answer    TEXT DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS curiosity_moments (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic     TEXT,
                    question  TEXT,
                    context   TEXT,
                    timestamp TEXT
                );
            """)

    def get_next_gap(self) -> Optional[tuple[str, str]]:
        """
        Returns next knowledge gap to ask about.
        Only gaps not yet asked. Only when natural moment arises.
        """
        with sqlite3.connect(CURIOSITY_DB) as conn:
            asked = {r[0] for r in conn.execute("SELECT gap FROM asked_gaps").fetchall()}

        for gap_key, question in self.KNOWLEDGE_GAPS:
            if gap_key not in asked:
                return (gap_key, question)
        return None

    def mark_asked(self, gap_key: str, answer: str = ""):
        with sqlite3.connect(CURIOSITY_DB) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO asked_gaps (gap, asked_at, answered, answer)
                VALUES (?,?,?,?)
            """, (gap_key, datetime.now().isoformat(), 1 if answer else 0, answer))

    def record_answer(self, gap_key: str, answer: str):
        """Store answer to a gap in personal profile and memory."""
        self.mark_asked(gap_key, answer)
        self.personal.update(gap_key, answer)
        self.memory.remember(Memory(
            content=f"Personal insight [{gap_key}]: {answer}",
            expert=MemoryExpert.PEAK,
            emotional_weight=0.85, domain_overlap=0.9,
            person_importance=1.0, novelty_score=0.9,
        ))

    def should_ask_now(self, conversation_length: int,
                        last_asked_turns_ago: int) -> bool:
        """
        Only ask curiosity questions at natural moments.
        Never mid-task. Only when conversation is flowing.
        """
        # Don't ask in first 3 turns
        if conversation_length < 3:
            return False
        # Don't ask if we just asked recently
        if last_asked_turns_ago < 8:
            return False
        return True

    async def notice_pattern_gap(self, recent_queries: list[str]) -> Optional[str]:
        """
        Notice patterns in what the user asks and surface curious observations.
        "You've asked about deployment 7 times this week — is there something specific you're working toward?"
        """
        if len(recent_queries) < 5:
            return None

        # Count topic frequency
        topics: dict[str, int] = {}
        for q in recent_queries[-15:]:
            words = q.lower().split()
            for w in words:
                if len(w) > 4:
                    topics[w] = topics.get(w, 0) + 1

        # Find strong patterns
        top = sorted(topics.items(), key=lambda x: x[1], reverse=True)[:3]
        strong = [(w, c) for w, c in top if c >= 3]

        if strong:
            word, count = strong[0]
            return (f"I've noticed you've been asking about '{word}' a lot lately — "
                    f"{count} times in recent conversations. "
                    f"Is there a specific goal driving that?")
        return None


class SelfReflectionEngine:
    """
    Jarvis reflects on its own performance.
    Weekly self-evaluation — not of the user, but of itself.

    Questions it asks itself:
    - Where did I give generic answers when I had specific context?
    - What questions did I fail to follow up on?
    - What patterns am I missing about this person?
    - Where is my memory coverage weakest?
    """

    def __init__(self, memory: MemoryStore, personal):
        self.memory   = memory
        self.personal = personal
        self.client   = anthropic.Anthropic()
        self._performance_log: list[dict] = []

    def log_interaction(self, query: str, answer: str,
                         tier: str, latency_ms: float,
                         had_memory: bool, had_consequence: bool):
        """Log each interaction for weekly reflection."""
        self._performance_log.append({
            "query":           query[:100],
            "tier":            tier,
            "latency_ms":      latency_ms,
            "had_memory":      had_memory,
            "had_consequence": had_consequence,
            "timestamp":       datetime.now().isoformat(),
        })
        # Keep last 200
        if len(self._performance_log) > 200:
            self._performance_log = self._performance_log[-200:]

    async def weekly_self_reflection(self) -> str:
        """
        Jarvis evaluates itself.
        Returns honest self-assessment + improvement plan.
        """
        if not self._performance_log:
            return "No interactions to reflect on yet."

        profile  = self.personal.get_identity_vector()
        mem_stats = self.memory.stats()

        # Performance metrics
        total         = len(self._performance_log)
        tier3_pct     = sum(1 for l in self._performance_log if l["tier"] == "THREE") / total * 100
        avg_latency   = sum(l["latency_ms"] for l in self._performance_log) / total
        memory_hit    = sum(1 for l in self._performance_log if l["had_memory"]) / total * 100
        consequence_hit = sum(1 for l in self._performance_log if l["had_consequence"]) / total * 100

        try:
            msg = self.client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=400,
                messages=[{"role": "user", "content":
                    f"I am Jarvis, a personal AI OS for {profile.get('name')}.\n"
                    f"Weekly self-reflection:\n\n"
                    f"Performance this week:\n"
                    f"- {total} interactions\n"
                    f"- {tier3_pct:.0f}% required full LLM (target: <5%)\n"
                    f"- {avg_latency:.0f}ms average latency\n"
                    f"- {memory_hit:.0f}% had relevant memory context\n"
                    f"- {consequence_hit:.0f}% triggered consequence modeling\n"
                    f"- Memory store: {mem_stats.get('warm',0)} memories, "
                    f"{mem_stats.get('people',0)} people\n\n"
                    f"What am I doing well? Where am I falling short?\n"
                    f"What one thing would most improve my service to {profile.get('name')}?\n"
                    f"Be specific and honest — this is for my own improvement."
                }]
            )
            reflection = msg.content[0].text.strip()

            # Store self-reflection as peak memory
            self.memory.remember(Memory(
                content=f"Self-reflection: {reflection[:200]}",
                expert=MemoryExpert.PEAK,
                emotional_weight=0.7, domain_overlap=0.95,
                person_importance=0.9, novelty_score=0.85,
            ))
            return reflection
        except Exception:
            return "Self-reflection unavailable this week."

    def quick_stats(self) -> dict:
        if not self._performance_log:
            return {"interactions": 0}
        total = len(self._performance_log)
        return {
            "interactions":    total,
            "tier3_pct":       round(sum(1 for l in self._performance_log if l["tier"]=="THREE")/total*100, 1),
            "avg_latency_ms":  round(sum(l["latency_ms"] for l in self._performance_log)/total, 1),
            "memory_hit_pct":  round(sum(1 for l in self._performance_log if l["had_memory"])/total*100, 1),
        }
