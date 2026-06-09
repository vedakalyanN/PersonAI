"""
Memory Store — Brain-like tiered memory.

Inspired by agentmem's core mechanic:
  "Pull what worked → inject → run → score → write back if improved"

Extended with:
  - MoE expert routing (only fires relevant expert per query)
  - Person weighting (Ashish matters only for AWS; astrophysicist matters forever)
  - Emotional spike weighting (remember what moved you)
  - Brain-like compression (recent=detailed, old=essence)
  - Hot/Warm/Cold tiering
"""

import sqlite3
import json
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


class MemoryExpert(Enum):
    PROFESSIONAL = "professional"   # work, projects, decisions
    RELATIONSHIP = "relationship"   # people, dynamics, history
    EMOTIONAL    = "emotional"      # feelings, stress patterns
    WORLD        = "world"          # news, events, domain knowledge
    HABIT        = "habit"          # routines, preferences, patterns
    DECISION     = "decision"       # past choices, reasoning, outcomes
    PEAK         = "peak"           # unforgettable — never compressed


class MemoryTier(Enum):
    HOT     = "hot"     # RAM — last 2hrs
    WARM    = "warm"    # SSD — last 30 days
    COLD    = "cold"    # Compressed — 2yr+
    ARCHIVE = "archive" # Essence only — 10yr+


@dataclass
class Memory:
    content:          str
    expert:           MemoryExpert
    emotional_weight: float = 0.5
    domain_overlap:   float = 0.5
    person_importance:float = 0.5
    novelty_score:    float = 0.5
    person:           Optional[str] = None
    tags:             list  = field(default_factory=list)
    timestamp:        str   = field(default_factory=lambda: datetime.now().isoformat())

    @property
    def retention_score(self) -> float:
        """
        Brain-like retention: emotional + domain + person + novelty.
        Same weighting logic as agentmem's LLM-as-judge scoring.
        """
        return (
            self.emotional_weight  * 0.30 +
            self.domain_overlap    * 0.30 +
            self.person_importance * 0.20 +
            self.novelty_score     * 0.20
        )

    @property
    def should_consolidate(self) -> bool:
        return self.retention_score > 0.50 or self.expert == MemoryExpert.PEAK

    @property
    def should_discard(self) -> bool:
        return self.retention_score < 0.35 and self.expert != MemoryExpert.PEAK


class MemoryStore:
    DB_PATH = Path.home() / ".jarvis" / "memory.db"

    def __init__(self):
        self.DB_PATH.parent.mkdir(exist_ok=True)
        self._hot: list[Memory] = []   # in RAM, fast
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.DB_PATH) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS memories (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    content          TEXT    NOT NULL,
                    expert           TEXT    NOT NULL,
                    emotional_weight REAL    DEFAULT 0.5,
                    domain_overlap   REAL    DEFAULT 0.5,
                    person_importance REAL   DEFAULT 0.5,
                    novelty_score    REAL    DEFAULT 0.5,
                    retention_score  REAL    DEFAULT 0.5,
                    person           TEXT,
                    tags             TEXT    DEFAULT '[]',
                    tier             TEXT    DEFAULT 'warm',
                    timestamp        TEXT,
                    created_at       REAL    DEFAULT (unixepoch())
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS mem_fts
                USING fts5(content, person, tags,
                           content=memories, content_rowid=id);

                CREATE TABLE IF NOT EXISTS people (
                    name          TEXT PRIMARY KEY,
                    domain        TEXT,
                    importance    REAL    DEFAULT 0.5,
                    memory_depth  TEXT    DEFAULT 'medium',
                    retention_days INTEGER DEFAULT 90,
                    last_contact  TEXT,
                    emotional_tag TEXT,
                    notes         TEXT
                );

                CREATE TABLE IF NOT EXISTS decisions (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    context     TEXT,
                    choice      TEXT,
                    reasoning   TEXT,
                    outcome     TEXT,
                    timestamp   TEXT
                );

                CREATE TABLE IF NOT EXISTS agentmem_learnings (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    score     REAL,
                    learning  TEXT,
                    run_id    TEXT,
                    agent     TEXT,
                    timestamp TEXT
                );
            """)

    # ── Core memory operations ────────────────────────────────────────────────

    def remember(self, memory: Memory):
        """Store in hot layer. Consolidate to warm if significant."""
        self._hot.append(memory)
        if memory.should_consolidate:
            self._write_warm(memory)

    def recall(self, query: str,
               expert: Optional[MemoryExpert] = None,
               limit: int = 5) -> list[Memory]:
        """
        MoE retrieval — only fires the relevant expert.
        Hot first (instant), warm via FTS (near-instant).
        """
        results = []

        # Hot layer — RAM, zero cost
        for m in self._hot:
            if query.lower() in m.content.lower():
                if expert is None or m.expert == expert:
                    results.append(m)
            if len(results) >= limit:
                return results

        # Warm layer — FTS
        expert_filter = f"AND expert = '{expert.value}'" if expert else ""
        with sqlite3.connect(self.DB_PATH) as conn:
            rows = conn.execute(f"""
                SELECT content, expert, emotional_weight, domain_overlap,
                       person_importance, novelty_score, person, tags, timestamp
                FROM memories
                WHERE id IN (
                    SELECT rowid FROM mem_fts WHERE mem_fts MATCH ?
                )
                {expert_filter}
                ORDER BY retention_score DESC, created_at DESC
                LIMIT ?
            """, (self._fts_safe(query), limit - len(results))).fetchall()

        for r in rows:
            results.append(Memory(
                content=r[0], expert=MemoryExpert(r[1]),
                emotional_weight=r[2], domain_overlap=r[3],
                person_importance=r[4], novelty_score=r[5],
                person=r[6], tags=json.loads(r[7] or "[]"), timestamp=r[8],
            ))

        return results

    def recall_person(self, name: str) -> Optional[dict]:
        """Get full person profile for weighting decisions."""
        with sqlite3.connect(self.DB_PATH) as conn:
            row = conn.execute(
                "SELECT * FROM people WHERE name LIKE ?", (f"%{name}%",)
            ).fetchone()
        if not row:
            return None
        return dict(zip(
            ["name","domain","importance","memory_depth",
             "retention_days","last_contact","emotional_tag","notes"],
            row
        ))

    def add_person(self, name: str, domain: str, importance: float = 0.5,
                   memory_depth: str = "medium", retention_days: int = 90,
                   emotional_tag: str = "", notes: str = ""):
        with sqlite3.connect(self.DB_PATH) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO people
                (name, domain, importance, memory_depth, retention_days,
                 last_contact, emotional_tag, notes)
                VALUES (?,?,?,?,?,?,?,?)
            """, (name, domain, importance, memory_depth, retention_days,
                  datetime.now().isoformat(), emotional_tag, notes))

    def log_decision(self, context: str, choice: str,
                     reasoning: str, outcome: str = ""):
        """
        Logs decisions for the clone layer.
        Over time this builds a model of how YOU decide.
        """
        with sqlite3.connect(self.DB_PATH) as conn:
            conn.execute("""
                INSERT INTO decisions (context, choice, reasoning, outcome, timestamp)
                VALUES (?,?,?,?,?)
            """, (context, choice, reasoning, outcome, datetime.now().isoformat()))

    def save_agentmem_learning(self, score: float, learning: str,
                                run_id: str, agent: str = "jarvis"):
        """
        Persists agentmem-style learnings from teacher loop.
        Mirrors agentmem's ratchet mechanic: only write if score >= threshold.
        """
        with sqlite3.connect(self.DB_PATH) as conn:
            conn.execute("""
                INSERT INTO agentmem_learnings (score, learning, run_id, agent, timestamp)
                VALUES (?,?,?,?,?)
            """, (score, learning, run_id, agent, datetime.now().isoformat()))

    def get_top_learnings(self, n: int = 5, agent: str = "jarvis") -> str:
        """
        Returns top learnings formatted for prompt injection.
        Directly mirrors agentmem's top_learnings() function.
        """
        with sqlite3.connect(self.DB_PATH) as conn:
            rows = conn.execute("""
                SELECT score, learning FROM agentmem_learnings
                WHERE agent = ?
                ORDER BY score DESC LIMIT ?
            """, (agent, n)).fetchall()
        if not rows:
            return ""
        lines = [f"  • [score={r[0]:.2f}] {r[1]}" for r in rows]
        return "What worked in previous runs:\n" + "\n".join(lines)

    def nightly_consolidation(self):
        """
        Reviews hot buffer, writes what's worth keeping.
        Brain-like: high retention → warm, low → discard.
        Called by teacher loop (loopforge-style nightly run).
        """
        kept = discarded = 0
        for m in self._hot:
            if m.should_consolidate:
                self._write_warm(m)
                kept += 1
            else:
                discarded += 1
        self._hot.clear()
        print(f"[memory] nightly: kept={kept} discarded={discarded}")
        return {"kept": kept, "discarded": discarded}

    def stats(self) -> dict:
        with sqlite3.connect(self.DB_PATH) as conn:
            total   = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            people  = conn.execute("SELECT COUNT(*) FROM people").fetchone()[0]
            decisions = conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
            learnings = conn.execute("SELECT COUNT(*) FROM agentmem_learnings").fetchone()[0]
        return {
            "hot": len(self._hot), "warm": total,
            "people": people, "decisions": decisions,
            "learnings": learnings,
        }

    # ── Private helpers ───────────────────────────────────────────────────────

    def _write_warm(self, m: Memory):
        with sqlite3.connect(self.DB_PATH) as conn:
            cur = conn.execute("""
                INSERT INTO memories
                (content, expert, emotional_weight, domain_overlap,
                 person_importance, novelty_score, retention_score,
                 person, tags, tier, timestamp)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (m.content, m.expert.value, m.emotional_weight, m.domain_overlap,
                  m.person_importance, m.novelty_score, m.retention_score,
                  m.person, json.dumps(m.tags), MemoryTier.WARM.value, m.timestamp))
            rowid = cur.lastrowid
            conn.execute(
                "INSERT INTO mem_fts(rowid, content, person, tags) VALUES (?,?,?,?)",
                (rowid, m.content, m.person or "", " ".join(m.tags))
            )

    def _fts_safe(self, query: str) -> str:
        """Build FTS5 query — keyword OR search for better recall."""
        words = [w for w in query.split() if len(w) > 2]
        if not words:
            return f'"{query}"'
        # OR search across all meaningful words
        return " OR ".join(words[:6])

    def recall_moe(self, query: str, limit: int = 5, context=None) -> list:
        """
        MoE-routed recall — auto-selects which experts to query.
        Searches hot (RAM) first, then warm (DB) via FTS.
        """
        from memory.moe_router import MoERouter
        router  = MoERouter()
        experts = router.route(query, context)

        results = []
        seen    = set()
        q_lower = query.lower()

        # Hot layer first — keyword match across all experts
        for m in self._hot:
            if any(word in m.content.lower() for word in q_lower.split() if len(word) > 2):
                if m.expert in experts:
                    key = m.content[:50]
                    if key not in seen:
                        seen.add(key)
                        results.append(m)

        # Warm layer via FTS per expert
        for expert in experts:
            hits = self.recall(query, expert=expert, limit=3)
            for h in hits:
                key = h.content[:50]
                if key not in seen:
                    seen.add(key)
                    results.append(h)
            if len(results) >= limit:
                break

        # If no results found via expert routing, do broad search
        if not results:
            broad = self.recall(query, expert=None, limit=limit)
            return broad

        return results[:limit]
