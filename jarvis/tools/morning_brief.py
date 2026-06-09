"""
Morning Brief — Daily digest that runs before you wake up.

Pulls from:
  - Google Calendar (today's events)
  - Gmail (important unread)
  - World Agent (relevant news)
  - Life Agent (nudges)
  - Memory (anything Jarvis wants to surface)

Delivered via voice on boot or Telegram.
Scheduled by TeacherLoop at 6:30am.
"""

from datetime import datetime


class MorningBrief:
    def __init__(self, memory, personal, gmail=None, calendar=None, world_agent=None, life_agent=None):
        self.memory       = memory
        self.personal     = personal
        self.gmail        = gmail
        self.calendar     = calendar
        self.world_agent  = world_agent
        self.life_agent   = life_agent

    async def generate(self) -> str:
        name    = self.personal.get_name()
        hour    = datetime.now().hour
        greeting = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"

        sections = [f"{greeting}, {name}. Here's your brief.\n"]

        # Calendar
        if self.calendar and self.calendar.connected:
            events = self.calendar.get_today()
            if events:
                sections.append("📅 Today:\n" + self.calendar.format_for_brief(events))
            else:
                sections.append("📅 Calendar clear today.")
        else:
            sections.append("📅 Calendar: connect Google Calendar for your schedule.")

        # Email
        if self.gmail and self.gmail.connected:
            emails = self.gmail.get_recent(count=5)
            if emails:
                sections.append("\n📧 Inbox:\n" + self.gmail.format_for_brief(emails))
        else:
            sections.append("\n📧 Email: connect Gmail for inbox summary.")

        # World awareness
        if self.world_agent:
            alerts = await self.world_agent.check_and_alert()
            if alerts:
                sections.append("\n🌍 Worth your attention:\n" + "\n".join(alerts[:3]))

        # Life nudges
        if self.life_agent:
            nudges = self.life_agent._nudges()
            if nudges:
                sections.append(f"\n💡 {nudges}")

        # Learnings from agentmem
        learnings = self.memory.get_top_learnings(n=1)
        if learnings:
            sections.append(f"\n🧠 Memory note: {learnings.split(chr(10))[1].strip() if chr(10) in learnings else ''}")

        sections.append("\nWhat would you like to focus on first?")
        return "\n".join(s for s in sections if s)
