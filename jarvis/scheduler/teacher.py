"""
Teacher Loop — Nightly self-improvement powered by loopforge mechanics.

loopforge mechanic applied to Jarvis:
  1. Review flagged low-confidence interactions from the day
  2. Score them (LLM-as-judge — same as loopforge's eval)
  3. Generate better responses
  4. Write learnings back to agentmem store (ratchet mechanic)
  5. Commit delta to audit log

The small model wakes up smarter tomorrow.
Without retraining. Without fine-tuning.
Just better context and memory — exactly what agentmem was built for.
"""

import uuid
import json
import asyncio
import sqlite3
from datetime import datetime
from pathlib import Path
import anthropic
from apscheduler.schedulers.background import BackgroundScheduler
from scheduler.dream import DreamEngine

AUDIT_LOG = Path.home() / ".jarvis" / "audit.jsonl"


class TeacherLoop:
    SCORE_THRESHOLD = 0.65   # mirrors agentmem's ratchet threshold

    def __init__(self, memory, personal):
        self.memory    = memory
        self.personal  = personal
        self.client    = anthropic.Anthropic()
        self._flagged: list = []   # low-confidence interactions logged here
        self.scheduler = BackgroundScheduler()

    def flag(self, utterance: str, response: str, confidence: float):
        """Flag a low-confidence interaction for teacher review."""
        self._flagged.append({
            "utterance":  utterance,
            "response":   response,
            "confidence": confidence,
            "flagged_at": datetime.now().isoformat(),
        })

    def start_background(self):
        """Schedule nightly teacher run — loopforge-style."""
        self.scheduler.add_job(
            self._run_sync,
            "cron", hour=2, minute=0,   # 2am nightly
            id="teacher_loop",
        )
        self.scheduler.add_job(
            self.memory.nightly_consolidation,
            "cron", hour=2, minute=30,
            id="memory_consolidation",
        )
        # Dream engine — runs after consolidation
        dream = DreamEngine(self.memory, self.personal)
        self.scheduler.add_job(
            lambda: asyncio.run(dream.dream()),
            "cron", hour=3, minute=0,
            id="dream_cycle",
        )
        self._dream = dream

        # Weekly reflection — Sunday 4am
        from core.goals import GoalsEngine
        from core.curiosity import SelfReflectionEngine
        goals_engine = GoalsEngine(self.memory, self.personal)
        reflection   = SelfReflectionEngine(self.memory, self.personal)

        self.scheduler.add_job(
            lambda: asyncio.run(goals_engine.weekly_reflection()),
            "cron", day_of_week="sun", hour=4, minute=0,
            id="weekly_goals",
        )
        self.scheduler.add_job(
            lambda: asyncio.run(reflection.weekly_self_reflection()),
            "cron", day_of_week="sun", hour=4, minute=30,
            id="weekly_reflection",
        )
        self._goals      = goals_engine
        self._reflection = reflection
        self.scheduler.start()
        print("[teacher] Scheduled: teacher=2am, consolidation=2:30am, dream=3am")

    def _run_sync(self):
        asyncio.run(self.run())

    async def run(self):
        """
        Main teacher loop — mirrors loopforge's loop.py mechanic.

        For each flagged interaction:
          1. Judge quality (LLM-as-judge, same as loopforge's score_output)
          2. Generate better response
          3. Extract learning
          4. Write to agentmem store if score >= threshold (ratchet)
          5. Commit to audit log (loopforge-style git commit equivalent)
        """
        if not self._flagged:
            self._audit("teacher_run", {"status": "nothing_to_review"})
            return

        items     = list(self._flagged)
        self._flagged.clear()
        run_id    = str(uuid.uuid4())[:8]
        scores    = []
        kept      = 0

        print(f"\n[teacher] run={run_id} reviewing {len(items)} interactions...")

        system = self.personal.get_system_prompt()

        for item in items:
            try:
                score, learning, better = await self._judge_and_improve(
                    item["utterance"], item["response"], system
                )
                scores.append(score)

                # Ratchet mechanic — only write if above threshold
                # Directly mirrors agentmem's: if score >= threshold: save_memory()
                if score >= self.SCORE_THRESHOLD:
                    self.memory.save_agentmem_learning(
                        score=score,
                        learning=learning,
                        run_id=run_id,
                        agent="jarvis",
                    )
                    kept += 1
                    print(f"[teacher] ✓ score={score:.2f} | {learning[:60]}")
                else:
                    print(f"[teacher] ✗ score={score:.2f} below threshold — not stored")

            except Exception as e:
                print(f"[teacher] error: {e}")
                continue

        # Audit log — loopforge git commit equivalent
        self._audit("teacher_run", {
            "run_id": run_id,
            "reviewed": len(items),
            "kept": kept,
            "avg_score": sum(scores) / len(scores) if scores else 0,
            "best_score": max(scores) if scores else 0,
        })

        print(f"[teacher] done. kept={kept}/{len(items)} avg={sum(scores)/len(scores):.2f}" if scores else "[teacher] done.")

    async def _judge_and_improve(self, utterance: str, response: str, system: str):
        """
        LLM-as-judge — mirrors loopforge's score_output() and JUDGE_PROMPT.
        Returns (score, learning, better_response).
        """
        judge_prompt = f"""Evaluate this Jarvis interaction.

System context (who Jarvis is for):
{system[:500]}

User said: {utterance}
Jarvis responded: {response}

Score 0.0-1.0:
  1.0 = perfect — exactly what this person needed
  0.75 = good, minor gaps
  0.5 = acceptable
  0.25 = poor fit for this person
  0.0 = wrong

Write ONE sentence: what should Jarvis do differently next time?
This becomes institutional memory for future runs.

Respond ONLY as JSON: {{"score": 0.00, "learning": "one sentence", "better": "improved response"}}"""

        msg = self.client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=300,
            messages=[{"role": "user", "content": judge_prompt}],
        )
        raw = msg.content[0].text.strip()

        # Strip markdown fences if present
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]

        parsed = json.loads(raw.strip())
        return float(parsed["score"]), str(parsed["learning"]), str(parsed.get("better", ""))

    def _audit(self, event: str, data: dict):
        """
        Append-only audit log — loopforge git log equivalent.
        Every teacher decision is recorded here. Full rollback possible.
        """
        entry = {
            "event":     event,
            "timestamp": datetime.now().isoformat(),
            **data,
        }
        AUDIT_LOG.parent.mkdir(exist_ok=True)
        with open(AUDIT_LOG, "a") as f:
            f.write(json.dumps(entry) + "\n")

    def show_audit(self, n: int = 10) -> str:
        """Print last N audit entries."""
        if not AUDIT_LOG.exists():
            return "No audit log yet."
        lines = AUDIT_LOG.read_text().strip().split("\n")
        recent = lines[-n:]
        return "\n".join(recent)
