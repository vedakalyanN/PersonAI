"""
Behavioral State Engine

Reads your state from patterns across messages, not tone in a single one.

Single message:  "deploy this"          → could be anything
Pattern:         8 deployment questions,
                 short clipped answers,
                 asking at 11pm         → execution mode, under pressure

States it tracks:
  EXECUTION      — heads down, shipping, don't slow me down
  EXPLORATION    — curious, learning, open to depth
  PLANNING       — thinking ahead, strategic questions
  STRESSED       — short messages, urgent words, late hours
  RECOVERY       — lighter questions, more personal, slower pace
  SEARCHING      — job/career signals, interview prep patterns
  CREATIVE       — hypotheticals, what-ifs, future thinking
  FOCUSED        — single topic deep dive, don't context switch

How it works:
  Every message → extract signals
  Signals accumulate → state weights update (like gradient descent)
  State weights → shape every response, memory routing, consequence threshold
  Never resets — state transitions smoothly like real life

Why this beats emotion detection:
  Emotion detection: reads this message
  State inference:   reads the last 30 messages
  One is a snapshot. The other is a pattern.
"""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional
from collections import Counter


STATE_DB = Path.home() / ".jarvis" / "state.db"


@dataclass
class BehavioralState:
    # State weights — sum to 1.0
    execution:   float = 0.0
    exploration: float = 0.0
    planning:    float = 0.0
    stressed:    float = 0.0
    recovery:    float = 0.0
    searching:   float = 0.0
    creative:    float = 0.0
    focused:     float = 0.0

    # Meta
    dominant:    str   = "neutral"
    confidence:  float = 0.0
    updated_at:  str   = ""

    def to_dict(self) -> dict:
        return {
            "execution":   round(self.execution, 3),
            "exploration": round(self.exploration, 3),
            "planning":    round(self.planning, 3),
            "stressed":    round(self.stressed, 3),
            "recovery":    round(self.recovery, 3),
            "searching":   round(self.searching, 3),
            "creative":    round(self.creative, 3),
            "focused":     round(self.focused, 3),
            "dominant":    self.dominant,
            "confidence":  round(self.confidence, 3),
        }

    def normalize(self):
        total = sum([
            self.execution, self.exploration, self.planning,
            self.stressed, self.recovery, self.searching,
            self.creative, self.focused,
        ])
        if total > 0:
            self.execution   /= total
            self.exploration /= total
            self.planning    /= total
            self.stressed    /= total
            self.recovery    /= total
            self.searching   /= total
            self.creative    /= total
            self.focused     /= total

        scores = self.to_dict()
        scores.pop("dominant"); scores.pop("confidence")
        self.dominant   = max(scores, key=scores.get)
        self.confidence = max(scores.values())
        self.updated_at = datetime.now().isoformat()


# ── Signal patterns → state mapping ──────────────────────────────────────────

EXECUTION_SIGNALS = [
    "deploy", "push", "ship", "release", "merge", "run", "fix", "patch",
    "urgent", "asap", "now", "quickly", "fast", "done", "finish", "complete",
]
EXPLORATION_SIGNALS = [
    "how does", "explain", "what is", "why does", "tell me about", "curious",
    "interesting", "learn", "understand", "deep dive", "elaborate",
]
PLANNING_SIGNALS = [
    "plan", "strategy", "roadmap", "next week", "next month", "prepare",
    "think about", "what if", "future", "goal", "should we", "approach",
]
STRESSED_SIGNALS = [
    "broken", "failed", "incident", "down", "error", "problem", "issue",
    "help", "stuck", "blocked", "not working", "why is", "nothing works",
]
RECOVERY_SIGNALS = [
    "relax", "weekend", "take a break", "chill", "easy", "simple",
    "something fun", "recommend", "suggest", "unwind",
]
SEARCHING_SIGNALS = [
    "interview", "resume", "job", "salary", "offer", "recruiter", "hiring",
    "linkedin", "application", "faang", "google", "amazon", "meta", "apple",
]
CREATIVE_SIGNALS = [
    "imagine", "what if", "hypothetical", "idea", "concept", "build",
    "invent", "design", "vision", "dream", "novel", "creative",
]

# Short message length = execution/stressed
SHORT_MSG_THRESHOLD = 8   # words
LATE_HOUR_THRESHOLD = 22  # 10pm+


class BehavioralStateEngine:
    """
    Tracks behavioral state across messages.
    Updates weights continuously — like gradient descent on your patterns.
    """

    DECAY    = 0.92    # how fast old signals fade (per message)
    LR       = 0.15    # learning rate — how fast new signals update weights

    def __init__(self):
        STATE_DB.parent.mkdir(exist_ok=True)
        self._init_db()
        self._state = self._load_state()
        self._recent_topics: list[str] = []
        self._message_count = 0

    def _init_db(self):
        with sqlite3.connect(STATE_DB) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS state_snapshots (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    state     TEXT,
                    dominant  TEXT,
                    timestamp TEXT
                );
                CREATE TABLE IF NOT EXISTS signal_log (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    message   TEXT,
                    signals   TEXT,
                    hour      INTEGER,
                    word_count INTEGER,
                    timestamp TEXT
                );
            """)

    def _load_state(self) -> BehavioralState:
        with sqlite3.connect(STATE_DB) as conn:
            row = conn.execute(
                "SELECT state FROM state_snapshots ORDER BY id DESC LIMIT 1"
            ).fetchone()
        if row:
            try:
                d = json.loads(row[0])
                s = BehavioralState()
                for k, v in d.items():
                    if hasattr(s, k) and isinstance(v, float):
                        setattr(s, k, v)
                s.dominant   = d.get("dominant", "neutral")
                s.confidence = d.get("confidence", 0.0)
                return s
            except Exception:
                pass
        return BehavioralState()

    def update(self, message: str) -> BehavioralState:
        """
        Process new message, update state weights.
        Core mechanic: decay old signals, add new ones, normalize.
        """
        self._message_count += 1
        m     = message.lower()
        words = m.split()
        hour  = datetime.now().hour

        # Extract signals from this message
        signals = self._extract_signals(m, words, hour)

        # Decay existing weights (old state fades)
        self._state.execution   *= self.DECAY
        self._state.exploration *= self.DECAY
        self._state.planning    *= self.DECAY
        self._state.stressed    *= self.DECAY
        self._state.recovery    *= self.DECAY
        self._state.searching   *= self.DECAY
        self._state.creative    *= self.DECAY
        self._state.focused     *= self.DECAY

        # Add new signal weights
        self._state.execution   += signals.get("execution",   0) * self.LR
        self._state.exploration += signals.get("exploration", 0) * self.LR
        self._state.planning    += signals.get("planning",    0) * self.LR
        self._state.stressed    += signals.get("stressed",    0) * self.LR
        self._state.recovery    += signals.get("recovery",    0) * self.LR
        self._state.searching   += signals.get("searching",   0) * self.LR
        self._state.creative    += signals.get("creative",    0) * self.LR
        self._state.focused     += signals.get("focused",     0) * self.LR

        # Normalize and find dominant
        self._state.normalize()

        # Persist every 5 messages
        if self._message_count % 5 == 0:
            self._save_snapshot()

        # Log signal
        with sqlite3.connect(STATE_DB) as conn:
            conn.execute(
                "INSERT INTO signal_log (message, signals, hour, word_count, timestamp) VALUES (?,?,?,?,?)",
                (message[:100], json.dumps(signals), hour, len(words), datetime.now().isoformat())
            )

        return self._state

    def _extract_signals(self, m: str, words: list, hour: int) -> dict:
        signals = {}

        def score(sig_list) -> float:
            hits = sum(1 for s in sig_list if s in m)
            return min(hits / 2.0, 1.0)

        signals["execution"]   = score(EXECUTION_SIGNALS)
        signals["exploration"] = score(EXPLORATION_SIGNALS)
        signals["planning"]    = score(PLANNING_SIGNALS)
        signals["stressed"]    = score(STRESSED_SIGNALS)
        signals["recovery"]    = score(RECOVERY_SIGNALS)
        signals["searching"]   = score(SEARCHING_SIGNALS)
        signals["creative"]    = score(CREATIVE_SIGNALS)

        # Short messages → execution or stressed
        if len(words) <= SHORT_MSG_THRESHOLD:
            signals["execution"] = max(signals["execution"], 0.3)
            if signals["stressed"] > 0:
                signals["stressed"] = max(signals["stressed"], 0.4)

        # Late hours → stressed or execution
        if hour >= LATE_HOUR_THRESHOLD or hour < 5:
            signals["stressed"]  = max(signals["stressed"],  0.25)
            signals["execution"] = max(signals["execution"], 0.20)

        # Single topic repeated → focused
        self._recent_topics.append(m[:30])
        if len(self._recent_topics) > 10:
            self._recent_topics = self._recent_topics[-10:]
        if len(set(w for t in self._recent_topics for w in t.split()
                    if len(w) > 4)) < 5:
            signals["focused"] = 0.5

        return signals

    def _save_snapshot(self):
        with sqlite3.connect(STATE_DB) as conn:
            conn.execute(
                "INSERT INTO state_snapshots (state, dominant, timestamp) VALUES (?,?,?)",
                (json.dumps(self._state.to_dict()),
                 self._state.dominant,
                 datetime.now().isoformat())
            )

    def get(self) -> BehavioralState:
        return self._state

    def get_response_style(self) -> str:
        """
        Returns style instruction based on current state.
        Injected into every prompt.
        """
        d = self._state.dominant
        c = self._state.confidence

        if c < 0.25:
            return ""  # not confident enough to adjust

        styles = {
            "execution":   "User is in execution mode — heads down, shipping. Be extremely brief. Action first, explanation never unless asked. One sentence max.",
            "exploration": "User is in exploration mode — curious and open. Go deep. Make connections. Offer the non-obvious angle.",
            "planning":    "User is in planning mode — thinking ahead. Surface trade-offs. Think multi-step. What are they not considering?",
            "stressed":    "User is stressed. Calm and direct. Solve first, context never. No preamble. No 'great question'.",
            "recovery":    "User is in recovery mode — lighter pace. Be warm. Don't push. Match the energy.",
            "searching":   "User is in job search mode. Frame things in terms of signal, positioning, and differentiation.",
            "creative":    "User is in creative mode — generative and exploratory. Match the energy. Go further than asked.",
            "focused":     "User is deep in one topic. Stay there. Don't introduce tangents. Go deeper.",
        }
        return styles.get(d, "")

    def get_memory_weight_modifier(self) -> dict:
        """
        Returns memory weight modifiers per domain based on state.
        Plugged into MoE router to bias which expert fires.

        Execution mode    → professional memories weighted up
        Searching mode    → relationship + world weighted up
        Stressed mode     → decision memories weighted up (past solutions)
        Creative mode     → peak + world memories weighted up
        """
        d = self._state.dominant
        c = self._state.confidence

        if c < 0.20:
            return {}

        modifiers = {
            "execution":   {"professional": 1.4, "decision": 1.2, "habit": 0.6},
            "exploration": {"world": 1.4, "peak": 1.3, "professional": 0.8},
            "planning":    {"decision": 1.5, "professional": 1.3, "habit": 1.1},
            "stressed":    {"decision": 1.6, "professional": 1.4, "emotional": 0.5},
            "recovery":    {"habit": 1.3, "relationship": 1.2, "professional": 0.6},
            "searching":   {"relationship": 1.4, "world": 1.3, "professional": 1.2},
            "creative":    {"peak": 1.5, "world": 1.3, "decision": 0.7},
            "focused":     {"professional": 1.5, "decision": 1.3},
        }
        return modifiers.get(d, {})

    def state_summary(self) -> str:
        s = self._state
        if s.confidence < 0.20:
            return "State: neutral (not enough signal yet)"
        bars = {
            k: "█" * int(getattr(s, k) * 20)
            for k in ["execution","exploration","planning","stressed",
                       "recovery","searching","creative","focused"]
            if getattr(s, k) > 0.05
        }
        lines = [f"  {k:12} {v} {getattr(s,k):.2f}" for k,v in bars.items()]
        return (f"Dominant: {s.dominant} (confidence={s.confidence:.2f})\n"
                + "\n".join(lines))

    def history(self, days: int = 7) -> list[dict]:
        """State history — how has state shifted over time."""
        cutoff = (datetime.now() - timedelta(days=days)).isoformat()
        with sqlite3.connect(STATE_DB) as conn:
            rows = conn.execute(
                "SELECT dominant, timestamp FROM state_snapshots WHERE timestamp > ? ORDER BY id",
                (cutoff,)
            ).fetchall()
        return [{"dominant": r[0], "timestamp": r[1]} for r in rows]
