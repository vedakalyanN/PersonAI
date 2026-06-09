"""
Life Agent — Phase 3
Calendar intelligence + life balance nudges.
Now wired to real Google Calendar and Gmail tools.
"""

from datetime import datetime
from memory.store import MemoryStore, Memory, MemoryExpert
from agents.personal.agent import PersonalAgent


class LifeAgent:
    def __init__(self, memory: MemoryStore, personal: PersonalAgent,
                 calendar=None, gmail=None):
        self.memory   = memory
        self.personal = personal
        self.calendar = calendar
        self.gmail    = gmail

    async def handle(self, query: str) -> str:
        q = query.lower()

        if "calendar" in q or "schedule" in q or "what's on" in q or "today" in q:
            return await self._calendar_summary()
        if "email" in q or "inbox" in q or "messages" in q:
            return self._email_summary()
        if "suggest" in q or "what should i do" in q or "free time" in q:
            return self._suggest_activity()
        if "block" in q and ("gym" in q or "workout" in q or "time" in q):
            return await self._block_time(query)
        if "brief" in q or "morning" in q:
            return await self._morning_summary()

        memories = self.memory.recall(query, expert=MemoryExpert.HABIT, limit=3)
        if memories:
            return "\n".join(f"• {m.content}" for m in memories)
        return self._suggest_activity()

    async def _calendar_summary(self) -> str:
        if self.calendar and self.calendar.connected:
            events = self.calendar.get_today()
            if not events:
                return "Calendar clear today. Want me to suggest how to use the time?"
            return "Today:\n" + self.calendar.format_for_brief(events)
        return "Calendar not connected. Say 'connect Google Calendar' to enable."

    def _email_summary(self) -> str:
        if self.gmail and self.gmail.connected:
            emails = self.gmail.get_recent(count=5)
            if not emails:
                return "Inbox clear."
            return "Recent emails:\n" + self.gmail.format_for_brief(emails)
        return "Gmail not connected. Say 'connect Gmail' to enable."

    async def _block_time(self, query: str) -> str:
        if self.calendar and self.calendar.connected:
            title = "Gym" if "gym" in query.lower() else "Blocked time"
            result = self.calendar.block_time(title, duration_mins=60)
            if result.get("created"):
                return f"Blocked '{title}' at {result.get('start', 'next available slot')}."
            return f"Couldn't block time: {result.get('error', 'unknown error')}"
        return "Calendar not connected."

    def _suggest_activity(self) -> str:
        interests  = self.personal.get("interests", [])
        location   = self.personal.get("location", "your area")
        priorities = self.personal.get("priority_stack", [])
        suggestions = []
        if "health" in [p.lower() for p in priorities[:4]]:
            suggestions.append("Block a workout session this week")
        if interests:
            suggestions.append(f"Look for {interests[0]} events in {location}")
        suggestions.append("Protect one evening this week for yourself")
        return "Suggestions:\n" + "\n".join(f"• {s}" for s in suggestions)

    def _nudges(self) -> str:
        nudges = [
            "No gym block seen this week.",
            "Consider protecting Sunday morning.",
        ]
        return "Life nudges:\n" + "\n".join(f"• {n}" for n in nudges)

    async def _morning_summary(self) -> str:
        parts = []
        cal_summary = await self._calendar_summary()
        parts.append(cal_summary)
        email_summary = self._email_summary()
        parts.append(email_summary)
        return "\n\n".join(parts)
