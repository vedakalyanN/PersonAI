"""
Futures Agent — Creative, first-principles thinking.

Not what exists. What COULD exist.
Filtered through your personal identity vector.

Modes:
  first_principles — strip assumptions, build from scratch
  cross_domain     — collide ideas from unrelated domains
  contradiction    — find truth in opposing ideas
  weak_signals     — surface what's coming before mainstream sees it
"""

import anthropic
from memory.store import MemoryStore, Memory, MemoryExpert
from agents.personal.agent import PersonalAgent


class FuturesAgent:
    def __init__(self, memory: MemoryStore, personal: PersonalAgent):
        self.memory   = memory
        self.personal = personal
        self.client   = anthropic.Anthropic()

    async def handle(self, query: str) -> str:
        q = query.lower()

        if "first principle" in q:
            return await self._first_principles(query)
        if "cross domain" in q or "collision" in q:
            return await self._cross_domain(query)
        if "weak signal" in q or "trend" in q:
            return await self._weak_signals(query)
        if "contradict" in q or "opposing" in q:
            return await self._contradiction(query)

        # Default: full creative mode
        return await self._creative(query)

    async def _creative(self, query: str) -> str:
        """
        Futures thinking filtered through your personal identity.
        Not generic creativity — YOUR creativity, supercharged.
        """
        v = self.personal.get_identity_vector()
        interests  = ", ".join(v["interests"][:5])
        background = v.get("background", "")
        horizon    = v.get("time_horizon", "long")

        system = f"""You are the Futures Agent for {v['name']}.

Your job: Think beyond what exists. Generate ideas that feel like they came
from the best version of {v['name']}'s mind — not generic creativity.

Their lens:
  Background: {background}
  Core interests: {interests}
  Time horizon: {horizon}
  Cognitive style: {v.get('cognitive_style', 'systems thinker')}

Rules:
  - Start from first principles, not from what already exists
  - Collide their specific domains in unexpected ways
  - Find the non-obvious direction nobody else is looking
  - Be specific and grounded, not vague and inspirational
  - Reference their actual background when relevant
  - Be willing to be wrong in interesting ways
  - Never give them what they'd Google themselves"""

        # Inject relevant memories — their past thinking on this topic
        memories = self.memory.recall(query, limit=3)
        mem_ctx = ""
        if memories:
            mem_ctx = "\n\nTheir past thinking on related topics:\n"
            for m in memories:
                mem_ctx += f"• {m.content}\n"

        msg = self.client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=800,
            system=system,
            messages=[{"role": "user", "content": query + mem_ctx}],
        )
        result = msg.content[0].text

        # Store as high-value memory — futures thinking is always novel
        self.memory.remember(Memory(
            content=f"Futures idea on '{query[:60]}': {result[:150]}",
            expert=MemoryExpert.DECISION,
            emotional_weight=0.8,
            domain_overlap=0.9,
            novelty_score=1.0,
        ))

        return result

    async def _first_principles(self, query: str) -> str:
        system = (
            "Strip all assumptions. Start from what is physically, mathematically, "
            "logically true. Build up from there. Never ask 'how have others solved this'. "
            "Ask 'how could this be solved if no solution existed yet'."
        )
        return await self._call(system, query)

    async def _cross_domain(self, query: str) -> str:
        interests = self.personal.get("interests", [])
        domains   = ", ".join(interests[:6]) if interests else "diverse fields"
        system = (
            f"Import ideas from these domains: {domains}. "
            "Force a collision with the user's question. "
            "Most breakthroughs come from importing ideas where they don't belong."
        )
        return await self._call(system, query)

    async def _contradiction(self, query: str) -> str:
        system = (
            "Find the strongest opposing view to the conventional answer. "
            "Hold both simultaneously. Find truth in the tension. "
            "The gap between opposing truths is where original ideas live."
        )
        return await self._call(system, query)

    async def _weak_signals(self, query: str) -> str:
        system = (
            "Surface what's coming before mainstream sees it. "
            "Look at fringe research, patent filings, contrarian thinkers, "
            "where smart money is quietly going. Connect dots across domains. "
            "Not prediction — structured foresight."
        )
        return await self._call(system, query)

    async def _call(self, system: str, query: str) -> str:
        v = self.personal.get_identity_vector()
        full_system = f"For {v['name']} ({v.get('role','')}, interests: {', '.join(v['interests'][:4])}).\n\n{system}"
        msg = self.client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=600,
            system=full_system,
            messages=[{"role": "user", "content": query}],
        )
        return msg.content[0].text
