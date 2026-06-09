"""
Communication Agent — Owns all messaging.

Drafts in YOUR voice using personal identity vector.
Handles email, Slack, text, social.
"""

import anthropic
from memory.store import MemoryStore, Memory, MemoryExpert
from agents.personal.agent import PersonalAgent


class CommunicationAgent:
    def __init__(self, memory: MemoryStore, personal: PersonalAgent):
        self.memory   = memory
        self.personal = personal
        self.client   = anthropic.Anthropic()

    async def handle(self, query: str) -> str:
        q = query.lower()

        if "draft" in q or "write" in q or "email" in q:
            return await self._draft(query)
        if "reply" in q or "respond" in q:
            return await self._reply(query)
        if "send" in q:
            return self._send_confirm(query)

        return await self._draft(query)

    async def _draft(self, context: str) -> str:
        style  = self.personal.get("communication_style", "concise")
        role   = self.personal.get("role", "professional")
        name   = self.personal.get_name()

        # Pull relevant relationship memory for context
        memories = self.memory.recall(context, expert=MemoryExpert.RELATIONSHIP, limit=2)
        mem_ctx  = ""
        if memories:
            mem_ctx = "\nContext from memory:\n" + "\n".join(f"- {m.content}" for m in memories)

        system = (
            f"You are drafting a message for {name}, a {role}. "
            f"Style: {style}. Sound like them, not like an AI. "
            f"No filler phrases. Direct and human.{mem_ctx}"
        )

        msg = self.client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=500,
            system=system,
            messages=[{"role": "user", "content": f"Draft: {context}"}],
        )
        draft = msg.content[0].text

        self.memory.remember(Memory(
            content=f"Drafted message: {context[:80]}",
            expert=MemoryExpert.PROFESSIONAL,
            novelty_score=0.3,
        ))

        return f"Draft:\n\n{draft}"

    async def _reply(self, context: str) -> str:
        return await self._draft(f"Reply to: {context}")

    def _send_confirm(self, context: str) -> str:
        return f"Ready to send. Confirm? (say 'yes send it' to proceed)\n\nMessage: {context}"
