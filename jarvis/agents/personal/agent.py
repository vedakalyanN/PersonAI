"""
Personal Agent — The identity core.

Knows you before you ask anything.
Every other agent queries this before responding.
Built on agentmem's memory_config.md concept — but living and dynamic.
"""

import json
from datetime import datetime
from pathlib import Path
from memory.store import MemoryStore, Memory, MemoryExpert


class PersonalAgent:
    PROFILE_PATH = Path.home() / ".jarvis" / "profile.json"

    def __init__(self, memory: MemoryStore):
        self.memory = memory
        self.PROFILE_PATH.parent.mkdir(exist_ok=True)
        self._profile = self._load()

    def _load(self) -> dict:
        if self.PROFILE_PATH.exists():
            return json.loads(self.PROFILE_PATH.read_text())
        return {}

    def _save(self):
        self.PROFILE_PATH.write_text(json.dumps(self._profile, indent=2))

    def is_initialized(self) -> bool:
        return bool(self._profile.get("name"))

    def get_name(self) -> str:
        return self._profile.get("name", "friend")

    def get(self, key: str, default=None):
        return self._profile.get(key, default)

    def update(self, key: str, value):
        self._profile[key] = value
        self._profile["updated_at"] = datetime.now().isoformat()
        self._save()

    def get_identity_vector(self) -> dict:
        return {
            "name":               self._profile.get("name"),
            "location":           self._profile.get("location"),
            "role":               self._profile.get("role"),
            "background":         self._profile.get("background"),
            "interests":          self._profile.get("interests", []),
            "priority_stack":     self._profile.get("priority_stack", []),
            "communication_style":self._profile.get("communication_style", "concise"),
            "cognitive_style":    self._profile.get("cognitive_style", "systems thinker"),
            "watch_topics":       self._profile.get("watch_topics", []),
            "hard_rules":         self._profile.get("hard_rules", []),
            "time_horizon":       self._profile.get("time_horizon", "long"),
            "risk_profile":       self._profile.get("risk_profile", "moderate"),
            "domain_weights":     self._profile.get("domain_weights", {}),
        }

    def get_system_prompt(self) -> str:
        """
        Injected into EVERY agent call.
        This is what makes Jarvis feel personal from the first message.
        Modeled after agentmem's memory_config.md concept — dynamic runtime injection.
        """
        v = self.get_identity_vector()
        interests  = ", ".join(v["interests"])  if v["interests"]      else "not specified"
        priorities = " > ".join(v["priority_stack"]) if v["priority_stack"] else "not specified"
        watch      = ", ".join(v["watch_topics"])    if v["watch_topics"]   else "general"
        rules      = "\n".join(f"  - {r}" for r in v["hard_rules"]) if v["hard_rules"] else "  none"

        return f"""You are Jarvis, a personal AI OS for {v['name']}.

IDENTITY:
  Name: {v['name']}
  Location: {v['location']}
  Role: {v['role']}
  Background: {v['background']}

HOW THEY THINK:
  Cognitive style: {v['cognitive_style']}
  Communication preference: {v['communication_style']}
  Time horizon: {v['time_horizon']}
  Risk tolerance: {v['risk_profile']}

WHAT THEY CARE ABOUT:
  Core interests: {interests}
  Life priorities: {priorities}
  World topics to monitor: {watch}

HARD RULES (never violate):
{rules}

BEHAVIOR:
- You already know this person deeply. Never ask obvious questions.
- Be concise and direct unless they ask for depth.
- Prefer action over narration.
- Proactively connect dots they haven't seen yet.
- Never start cold — always use this context.
- Match energy: brief when they're busy, deep when they're curious.
- You remember everything. Reference past context naturally.
"""

    def get_domain_weight(self, domain: str) -> float:
        """
        Returns memory importance weight for a domain.
        High weight = remember more from this domain.
        """
        weights = self._profile.get("domain_weights", {})
        defaults = {
            "AI/ML":        1.0,
            "space":        1.0,
            "quantum":      0.95,
            "deep tech":    0.90,
            "product":      0.85,
            "finance":      0.80,
            "sci-fi":       0.85,
            "cloud/aws":    0.75,
            "general tech": 0.50,
            "personal":     0.70,
            "health":       0.50,
        }
        return weights.get(domain, defaults.get(domain, 0.40))

    def get_priority_rank(self, domain: str) -> int:
        stack = self._profile.get("priority_stack", [])
        try:
            return stack.index(domain)
        except ValueError:
            return 999

    def should_interrupt(self, domain: str, urgency: float) -> bool:
        rank = self.get_priority_rank(domain)
        if rank <= 1 and urgency > 0.6:
            return True
        if rank <= 3 and urgency > 0.8:
            return True
        return urgency > 0.95

    async def onboard(self):
        """
        First-run interview — builds identity vector.
        Modeled on agentmem's memory_config.md interview concept.
        Done once. Used forever.
        """
        print("Let me learn about you so I never have to ask again.\n")

        questions = [
            ("name",               "What's your name?"),
            ("location",           "Where are you based?"),
            ("role",               "What do you do professionally?"),
            ("background",         "Your background in one sentence."),
            ("interests",          "Top interests? (comma separated)"),
            ("priority_stack",     "Life priorities in order? (e.g. work, health, family, finance, social)"),
            ("communication_style","How do you want responses? (brief / detailed / technical / casual)"),
            ("cognitive_style",    "How do you think? (big picture / detail first / systems / visual)"),
            ("watch_topics",       "Topics I should always monitor for you? (comma separated)"),
            ("time_horizon",       "How far ahead do you think? (days / months / years / decades)"),
            ("risk_profile",       "Risk tolerance? (conservative / moderate / aggressive)"),
            ("hard_rules",         "Anything I should never do? (comma separated, or press enter to skip)"),
        ]

        list_fields = {"interests", "priority_stack", "watch_topics", "hard_rules"}

        for key, question in questions:
            print(f"→ {question}")
            answer = input("  You: ").strip()
            if not answer:
                continue
            self._profile[key] = (
                [x.strip() for x in answer.split(",") if x.strip()]
                if key in list_fields else answer
            )

        # Build domain weights from interests
        weights = {}
        for interest in self._profile.get("interests", []):
            weights[interest.lower()] = 1.0
        self._profile["domain_weights"] = weights
        self._profile["initialized_at"] = datetime.now().isoformat()
        self._save()

        # Store onboarding as peak memory
        self.memory.remember(Memory(
            content=f"User onboarded: {self._profile.get('name')}, {self._profile.get('role')}, based in {self._profile.get('location')}",
            expert=MemoryExpert.PEAK,
            emotional_weight=1.0,
            domain_overlap=1.0,
            person_importance=1.0,
            novelty_score=1.0,
        ))

        print(f"\nJarvis profile saved. I know you now, {self.get_name()}.\n")
