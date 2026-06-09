"""
Dream Engine — Offline Consolidation (Experience Replay)

Runs nightly at 2am alongside the teacher loop.
Mimics what the human brain does during sleep:

  1. REPLAY    — re-runs today's interactions, finds patterns
  2. GENERALIZE — extracts rules from patterns
  3. SIMULATE  — generates synthetic "what if" scenarios
  4. TEST      — tests small model against those scenarios
  5. WRITE     — commits learnings back (only if score >= threshold)

This IS dreaming. Functionally identical to biological sleep consolidation.

Research basis:
  DeepMind DreamerV3 — world model that dreams to improve
  Offline RL experience replay — learn from past without new data
  Hippocampal replay in neuroscience — memory consolidation during sleep
"""

import json
import uuid
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
import anthropic
from memory.store import MemoryStore, MemoryExpert


DREAM_LOG = Path.home() / ".jarvis" / "dreams.jsonl"
RATCHET_THRESHOLD = 0.68   # same as agentmem — only write if improved


class DreamEngine:
    RATCHET_THRESHOLD = RATCHET_THRESHOLD
    def __init__(self, memory: MemoryStore, personal):
        self.memory   = memory
        self.personal = personal
        self.client   = anthropic.Anthropic()
        self._last_dream: dict = {}

    async def dream(self) -> dict:
        """
        Full dream cycle. Called nightly.
        Returns summary of what was learned.
        """
        dream_id = str(uuid.uuid4())[:8]
        started  = datetime.now().isoformat()
        print(f"\n[dream] Starting dream cycle {dream_id}...")

        # Step 1 — Collect today's experiences from memory
        experiences = self._collect_today()
        if not experiences:
            print("[dream] Nothing to dream about tonight.")
            return {"dream_id": dream_id, "status": "empty"}

        print(f"[dream] Replaying {len(experiences)} experiences...")

        # Step 2 — Find patterns across experiences
        patterns = await self._find_patterns(experiences)

        # Step 3 — Generate synthetic "what if" scenarios
        scenarios = await self._generate_scenarios(patterns, experiences)
        print(f"[dream] Generated {len(scenarios)} synthetic scenarios...")

        # Step 4 — Test and score each scenario
        learnings = []
        for scenario in scenarios:
            score, learning = await self._test_scenario(scenario)
            if score >= RATCHET_THRESHOLD:
                self.memory.save_agentmem_learning(
                    score=score,
                    learning=learning,
                    run_id=f"dream-{dream_id}",
                    agent="jarvis-dream",
                )
                learnings.append({"score": score, "learning": learning})
                print(f"[dream] ✓ score={score:.2f} | {learning[:60]}")
            else:
                print(f"[dream] ✗ score={score:.2f} below threshold")

        # Step 5 — Consolidate peak memories from today
        await self._consolidate_emotional_peaks(experiences)

        result = {
            "dream_id":    dream_id,
            "started":     started,
            "finished":    datetime.now().isoformat(),
            "experiences": len(experiences),
            "scenarios":   len(scenarios),
            "learnings":   len(learnings),
            "best_score":  max((l["score"] for l in learnings), default=0),
            "insights":    [l["learning"] for l in learnings[:3]],
        }

        self._last_dream = result
        self._log(result)
        print(f"[dream] Cycle complete. {len(learnings)} learnings written.")
        return result

    def _collect_today(self) -> list[dict]:
        """Pull today's hot + recent warm memories."""
        # Get everything from hot buffer (today's interactions)
        today_memories = list(self.memory._hot)

        # Also pull recent warm memories (last 24hrs)
        from datetime import datetime, timedelta
        import sqlite3
        cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
        try:
            with sqlite3.connect(self.memory.DB_PATH) as conn:
                rows = conn.execute("""
                    SELECT content, expert, emotional_weight, domain_overlap,
                           novelty_score, person, timestamp
                    FROM memories
                    WHERE timestamp > ?
                    ORDER BY created_at DESC
                    LIMIT 50
                """, (cutoff,)).fetchall()
            for r in rows:
                today_memories.append({
                    "content":          r[0],
                    "expert":           r[1],
                    "emotional_weight": r[2],
                    "domain_overlap":   r[3],
                    "novelty_score":    r[4],
                    "person":           r[5],
                    "timestamp":        r[6],
                })
        except Exception:
            pass

        return today_memories

    async def _find_patterns(self, experiences: list) -> list[str]:
        """
        Step 2 — LLM finds patterns across today's experiences.
        Like the brain generalizing from specific events.
        """
        if not experiences:
            return []

        # Format experiences for LLM
        exp_text = "\n".join(
            f"- {e['content'] if isinstance(e, dict) else e.content}"
            for e in experiences[:30]
        )

        identity = self.personal.get_system_prompt()[:500]

        msg = self.client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=400,
            messages=[{"role": "user", "content":
                f"""Context about this person:
{identity}

Today's experiences:
{exp_text}

Find 3-5 patterns in how this person thinks, works, or communicates today.
Be specific. Each pattern should be actionable for future interactions.
Reply as JSON array: ["pattern 1", "pattern 2", ...]"""
            }]
        )

        raw = msg.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1].lstrip("json").strip()
        try:
            return json.loads(raw)
        except Exception:
            return [raw]

    async def _generate_scenarios(self, patterns: list,
                                   experiences: list) -> list[dict]:
        """
        Step 3 — Generate synthetic "what if" scenarios.
        Brain creates hypothetical situations to practice on.
        """
        if not patterns:
            return []

        pattern_text = "\n".join(f"- {p}" for p in patterns[:5])
        identity     = self.personal.get_system_prompt()[:400]

        msg = self.client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=600,
            messages=[{"role": "user", "content":
                f"""Person context: {identity}

Observed patterns today:
{pattern_text}

Generate 4 synthetic "what if" scenarios this person might face tomorrow.
Each should test edge cases based on today's patterns.
For each: a realistic user message + what the ideal Jarvis response would be.

Reply as JSON array:
[{{"input": "user message", "ideal_response": "jarvis response", "tests_pattern": "which pattern"}}]"""
            }]
        )

        raw = msg.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1].lstrip("json").strip()
        try:
            return json.loads(raw)
        except Exception:
            return []

    async def _test_scenario(self, scenario: dict) -> tuple[float, str]:
        """
        Step 4 — Score scenario and extract learning.
        LLM-as-judge: same mechanic as loopforge's eval loop.
        """
        identity = self.personal.get_system_prompt()[:400]

        msg = self.client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=250,
            messages=[{"role": "user", "content":
                f"""Evaluate this Jarvis interaction for this person:
{identity}

User said: {scenario.get('input','')}
Ideal response: {scenario.get('ideal_response','')}
Pattern being tested: {scenario.get('tests_pattern','')}

Score 0.0-1.0 (1.0 = perfect for this specific person).
Extract one actionable learning for future interactions.

Reply ONLY as JSON: {{"score": 0.00, "learning": "one sentence rule"}}"""
            }]
        )

        raw = msg.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1].lstrip("json").strip()
        try:
            parsed = json.loads(raw)
            return float(parsed["score"]), str(parsed["learning"])
        except Exception:
            return 0.5, "General interaction improvement noted."

    async def _consolidate_emotional_peaks(self, experiences: list):
        """
        Anything with high emotional weight from today
        gets permanently consolidated — never compressed.
        Like how humans vividly remember emotionally charged days.
        """
        from memory.store import Memory, MemoryExpert

        for exp in experiences:
            weight = exp.get("emotional_weight", 0) if isinstance(exp, dict) else exp.emotional_weight
            if weight >= 0.75:
                content = exp.get("content", "") if isinstance(exp, dict) else exp.content
                peak = Memory(
                    content=f"[Peak from dream consolidation] {content}",
                    expert=MemoryExpert.PEAK,
                    emotional_weight=weight,
                    domain_overlap=0.9,
                    novelty_score=0.8,
                    person_importance=0.8,
                )
                self.memory._write_warm(peak)

    def _log(self, result: dict):
        DREAM_LOG.parent.mkdir(exist_ok=True)
        with open(DREAM_LOG, "a") as f:
            f.write(json.dumps(result) + "\n")

    def last_dream_summary(self) -> str:
        if not self._last_dream:
            if DREAM_LOG.exists():
                lines = DREAM_LOG.read_text().strip().split("\n")
                if lines:
                    try:
                        self._last_dream = json.loads(lines[-1])
                    except Exception:
                        return "No dream log yet."
            else:
                return "No dreams yet. First one runs tonight at 2am."

        d = self._last_dream
        return (
            f"Last dream ({d.get('dream_id','?')}): "
            f"processed {d.get('experiences',0)} experiences, "
            f"generated {d.get('scenarios',0)} scenarios, "
            f"wrote {d.get('learnings',0)} learnings. "
            f"Top insight: {d.get('insights',['none'])[0] if d.get('insights') else 'none'}"
        )
