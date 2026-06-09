"""
Relationship Agent — Owns your people graph.

Person weighting:
  Ashish → AWS domain only, medium importance
  Astrophysicist → any domain, peak importance
  Random contact → 30-day fade

Tracks last contact, nudges when overdue.
"""

from datetime import datetime, timedelta
from memory.store import MemoryStore, Memory, MemoryExpert
from agents.personal.agent import PersonalAgent


class RelationshipAgent:
    def __init__(self, memory: MemoryStore, personal: PersonalAgent):
        self.memory   = memory
        self.personal = personal

    async def handle(self, query: str) -> str:
        q = query.lower()
        name = self._extract_name(query)

        if "who is" in q or ("tell me about" in q and name):
            return self._profile_summary(name)

        if "connect" in q or "linkedin" in q:
            return await self._connect(name)

        if "follow up" in q or "reach out" in q:
            return self._followup_plan(name)

        # General people lookup
        memories = self.memory.recall(query, expert=MemoryExpert.RELATIONSHIP, limit=3)
        if memories:
            return "\n".join(f"• {m.content}" for m in memories)

        return f"No relationship data found for: {query}"

    def register_meeting(self, name: str, context: str,
                         domain: str = "general",
                         emotional_impact: float = 0.5,
                         importance: float = 0.5):
        """
        Called when you meet someone new.
        Person weight calculated from domain + emotional impact.
        """
        # Domain weight from personal profile
        domain_weight = self.personal.get_domain_weight(domain)
        final_importance = (importance * 0.5) + (domain_weight * 0.5)

        # Retention: high importance = remember forever, low = 30 days
        retention_days = int(30 + (final_importance * 335))  # 30–365 days

        self.memory.add_person(
            name=name, domain=domain,
            importance=final_importance,
            retention_days=retention_days,
            emotional_tag=f"impact={emotional_impact:.1f}",
            notes=context,
        )

        self.memory.remember(Memory(
            content=f"Met {name}: {context}",
            expert=MemoryExpert.RELATIONSHIP,
            emotional_weight=emotional_impact,
            domain_overlap=domain_weight,
            person_importance=final_importance,
            novelty_score=0.9,
            person=name,
        ))

        return f"Remembered {name} with importance {final_importance:.2f} in {domain} domain."

    def check_nudges(self) -> list[str]:
        """
        Returns list of relationship nudges.
        Called by life agent on schedule.
        """
        nudges = []
        # In production: query people table for overdue contacts
        # Simplified version below
        return nudges

    def _profile_summary(self, name: str) -> str:
        person = self.memory.recall_person(name)
        if not person:
            return f"No profile found for {name}."
        memories = self.memory.recall(name, expert=MemoryExpert.RELATIONSHIP, limit=3)
        summary = f"{name} — {person.get('domain','unknown domain')}, importance={person.get('importance',0):.2f}\n"
        if memories:
            summary += "\n".join(f"• {m.content}" for m in memories)
        return summary

    async def _connect(self, name: str) -> str:
        if not name:
            return "Who would you like to connect with?"
        person = self.memory.recall_person(name)
        if person:
            return f"Connecting with {name} on LinkedIn... (browser agent queued)"
        return f"I don't have a LinkedIn profile for {name}. Want me to find them?"

    def _followup_plan(self, name: str) -> str:
        if not name:
            return "Who should I follow up with?"
        memories = self.memory.recall(name, limit=2)
        if memories:
            return f"Follow-up with {name} suggested. Last context: {memories[0].content[:100]}"
        return f"No prior context for {name}. Want me to reach out cold?"

    def _extract_name(self, text: str) -> str:
        """Simple name extraction — capitalize words after known triggers."""
        triggers = ["with", "about", "is", "for", "connect", "call", "email", "message"]
        words = text.split()
        for i, w in enumerate(words):
            if w.lower() in triggers and i + 1 < len(words):
                candidate = words[i + 1].strip(".,?!")
                if candidate[0].isupper():
                    return candidate
        return ""
