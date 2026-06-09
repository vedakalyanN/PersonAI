"""
Self-Evaluation Loop — Phase 5

Pipeline:
  1. ANSWER     — respond immediately
  2. EVALUATE   — was that complete? what's missing?
  3. FOLLOW-UP  — ask ONE thing if genuinely valuable (threshold >0.72)
  4. STORE      — write learning back to memory

Never delays the answer. Runs async after response delivered.
"""

import asyncio
import json
from dataclasses import dataclass
from typing import Optional
import anthropic
from memory.store import MemoryStore, Memory, MemoryExpert


@dataclass
class EvalResult:
    complete:       bool
    missing:        str
    followup:       str
    followup_value: float
    learning:       str
    store:          bool


class SelfEvalLoop:
    FOLLOWUP_THRESHOLD = 0.72
    STORE_THRESHOLD    = 0.60

    def __init__(self, memory: MemoryStore, personal):
        self.memory   = memory
        self.personal = personal
        self.client   = anthropic.Anthropic()
        self._pending: list[str] = []

    async def evaluate(self, query: str, answer: str) -> EvalResult:
        profile = self.personal.get_identity_vector()
        prompt = f"""You just answered this person's question.

Person: {profile.get('name')}, {profile.get('role')}
Interests: {', '.join(profile.get('interests', [])[:4])}
Priorities: {' > '.join(profile.get('priority_stack', [])[:3])}

Question: {query}
Answer: {answer[:500]}

Self-evaluate honestly:
1. Was this complete for THIS specific person?
2. What context would have made it better?
3. Is there ONE follow-up worth asking? Only if it unlocks significantly more value.
4. What rule should be stored for next time?

Reply ONLY as JSON:
{{"complete": true, "missing": "", "followup": "", "followup_value": 0.0, "learning": "", "store": false}}"""

        try:
            msg = self.client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=250,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = msg.content[0].text.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1].lstrip("json").strip()
            d = json.loads(raw)
            return EvalResult(
                complete       = d.get("complete", True),
                missing        = d.get("missing", ""),
                followup       = d.get("followup", ""),
                followup_value = float(d.get("followup_value", 0.0)),
                learning       = d.get("learning", ""),
                store          = d.get("store", False),
            )
        except Exception:
            return EvalResult(True, "", "", 0.0, "", False)

    async def process(self, query: str, answer: str) -> Optional[str]:
        """Returns follow-up question if valuable, else None. Stores learning."""
        result = await self.evaluate(query, answer)

        if result.store and result.learning:
            self.memory.save_agentmem_learning(
                score=0.70, learning=result.learning,
                run_id="self-eval", agent="jarvis-eval",
            )
            self.memory.remember(Memory(
                content=f"Pattern: {result.learning}",
                expert=MemoryExpert.HABIT,
                emotional_weight=0.5, domain_overlap=0.7, novelty_score=0.6,
            ))

        if result.followup and result.followup_value >= self.FOLLOWUP_THRESHOLD:
            self._pending.append(result.followup)
            return result.followup

        return None

    def pop_followup(self) -> Optional[str]:
        return self._pending.pop(0) if self._pending else None
