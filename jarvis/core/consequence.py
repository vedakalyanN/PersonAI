"""
Consequence Engine — Anticipatory Intelligence

Every action has a consequence. Humans only surface the ones that matter.
This engine does the same — reasons forward from any answer,
filters by relevance to YOU, only speaks up when the consequence
crosses a threshold worth mentioning.

Not a warning system. A thinking partner.

Examples:
  "Thai restaurants"
  → you're sensitive to bird's eye chilli (health, high relevance)
  → the Massaman there is exceptional (preference, medium relevance)
  → 45min drive, you have a meeting at 8pm (time, high relevance)
  → you went with Ashish last time, it was awkward (social, low — skip)

  "Should I deploy this on Friday"
  → last Friday deploy caused a 2hr incident (professional, high)
  → your on-call rotation starts Monday (time, high)
  → team is at half capacity this week (professional, medium)

  "Book me a flight to SF next week"
  → NVIDIA conference is same week, hotels will be expensive (financial)
  → you said you wanted to avoid red-eye flights (preference)
  → weather forecast shows fog delays likely (world, medium)

The engine decides:
  - Which consequences are real
  - Which are relevant to THIS person
  - Which cross the threshold to mention
  - How to weave them in naturally (not as warnings)
"""

import asyncio
from dataclasses import dataclass
from typing import Optional
from memory.store import MemoryStore, MemoryExpert
from memory.moe_router import MoERouter, Context
from core.emotion import EmotionalSpikeDetector


@dataclass
class Consequence:
    content:    str        # what the consequence is
    domain:     str        # health, financial, time, social, professional, preference
    relevance:  float      # 0-1 — how relevant to this person right now
    urgency:    float      # 0-1 — how important to surface
    source:     str        # where it came from (memory, health profile, preference graph)
    positive:   bool       # is it a good consequence or a warning


# Relevance threshold — below this, stay silent like a human would
SURFACE_THRESHOLD = 0.55

# Domain weights per person — calibrated from personal profile
DEFAULT_DOMAIN_WEIGHTS = {
    "health":       0.95,  # almost always surface health consequences
    "safety":       1.00,  # always surface
    "financial":    0.75,  # surface when significant
    "time":         0.80,  # surface when tight
    "professional": 0.85,  # surface in work context
    "social":       0.60,  # only surface if strong signal
    "preference":   0.70,  # surface positive + strong negative
    "world":        0.50,  # only if very relevant
    "habit":        0.55,  # surface pattern breaks
}


class ConsequenceEngine:
    """
    Reasons forward from any query/answer pair.
    Returns only consequences worth mentioning to this specific person.
    """

    def __init__(self, memory: MemoryStore, personal, health_profile=None):
        self.memory         = memory
        self.personal       = personal
        self.health         = health_profile or HealthProfile()
        self.preference     = PreferenceGraph(memory)
        self.moe            = MoERouter()
        self._domain_weights = self._build_domain_weights()

    def _build_domain_weights(self) -> dict:
        weights = dict(DEFAULT_DOMAIN_WEIGHTS)
        # Adjust from personal profile
        priorities = self.personal.get("priority_stack", [])
        for i, p in enumerate(priorities[:5]):
            p = p.lower()
            if p in weights:
                weights[p] = min(1.0, weights[p] + (0.1 * (5 - i)))
        return weights

    async def reason(self, query: str, answer: str,
                     context: Optional[Context] = None) -> list[Consequence]:
        """
        Main entry point.
        Given what was asked and what was answered,
        find consequences worth surfacing.
        """
        consequences = []

        # Run all consequence checks in parallel
        checks = await asyncio.gather(
            self._check_health(query, answer),
            self._check_memory(query, answer, context),
            self._check_preference(query, answer),
            self._check_time(query, answer),
            self._check_financial(query, answer),
            self._check_professional(query, answer),
            return_exceptions=True,
        )

        for result in checks:
            if isinstance(result, list):
                consequences.extend(result)

        # Filter by relevance threshold
        relevant = [
            c for c in consequences
            if self._weighted_relevance(c) >= SURFACE_THRESHOLD
        ]

        # Sort: urgent first, then by relevance
        relevant.sort(key=lambda c: (c.urgency, self._weighted_relevance(c)), reverse=True)

        # Cap at 3 — humans don't list 10 consequences
        return relevant[:3]

    def _weighted_relevance(self, c: Consequence) -> float:
        domain_weight = self._domain_weights.get(c.domain, 0.5)
        return c.relevance * domain_weight

    def format(self, consequences: list[Consequence],
               answer: str) -> str:
        """
        Weave consequences naturally into the answer.
        Not as a warning list — as a thinking partner would say it.
        """
        if not consequences:
            return answer

        additions = []
        for c in consequences:
            additions.append(c.content)

        # Natural integration
        if len(additions) == 1:
            return f"{answer}\n\n{additions[0]}"
        elif len(additions) == 2:
            return f"{answer}\n\n{additions[0]} Also — {additions[1].lower()}"
        else:
            joined = additions[0] + " " + " ".join(additions[1:])
            return f"{answer}\n\n{joined}"

    # ── Individual consequence checkers ──────────────────────────────────────

    # Food domain associations — if query is about this food type,
    # check for ingredients commonly found in it
    FOOD_ASSOCIATIONS = {
        "thai":       ["bird's eye chilli", "peanuts", "fish sauce", "lemongrass"],
        "indian":     ["peanuts", "dairy", "ghee", "cumin"],
        "chinese":    ["soy", "msg", "sesame", "peanuts"],
        "italian":    ["gluten", "dairy", "tomato"],
        "mexican":    ["gluten", "dairy", "chilli"],
        "restaurant": [],  # generic — check all
    }

    async def _check_health(self, query: str, answer: str) -> list[Consequence]:
        """Check against health profile — allergies, intolerances, medications."""
        consequences = []
        q = (query + " " + answer).lower()

        # Expand query with food associations
        expanded = set(q.split())
        for food_type, ingredients in self.FOOD_ASSOCIATIONS.items():
            if food_type in q:
                expanded.update(ingredients)
        q_expanded = " ".join(expanded)

        for item, details in self.health.profile.items():
            if item.lower() in q or item.lower() in q_expanded:
                severity  = details.get("severity", 0.5)
                action    = details.get("action", "")
                msg       = details.get("message", f"Watch out — {item} is in this.")
                if action:
                    msg += f" {action}"

                consequences.append(Consequence(
                    content=msg,
                    domain="health",
                    relevance=severity,
                    urgency=severity,
                    source="health_profile",
                    positive=False,
                ))

        return consequences

    async def _check_memory(self, query: str, answer: str,
                             context: Optional[Context]) -> list[Consequence]:
        """Pull relevant memories — past experiences that bear on this moment."""
        consequences = []

        # Search memory for related past experiences
        memories = self.memory.recall_moe(query, limit=4, context=context)

        for m in memories:
            content = m.content.lower()

            # Past negative experience
            if any(w in content for w in ["problem", "issue", "failed", "bad", "wrong",
                                           "avoid", "don't", "never", "mistake", "incident"]):
                consequences.append(Consequence(
                    content=f"Worth knowing — {m.content}",
                    domain=self._expert_to_domain(m.expert),
                    relevance=m.retention_score * 0.85,
                    urgency=m.emotional_weight * 0.7,
                    source="memory",
                    positive=False,
                ))

            # Past positive experience strongly related
            elif m.retention_score > 0.75 and m.emotional_weight > 0.6:
                consequences.append(Consequence(
                    content=f"You might like — {m.content}",
                    domain=self._expert_to_domain(m.expert),
                    relevance=m.retention_score * 0.70,
                    urgency=0.3,
                    source="memory",
                    positive=True,
                ))

        return consequences

    async def _check_preference(self, query: str, answer: str) -> list[Consequence]:
        """Check preference graph — what you liked and didn't."""
        consequences = []
        prefs = self.preference.get_relevant(query)

        for pref in prefs[:2]:
            if pref["sentiment"] == "positive":
                consequences.append(Consequence(
                    content=f"You've enjoyed {pref['item']} before — might be worth trying here.",
                    domain="preference",
                    relevance=pref["strength"],
                    urgency=0.25,
                    source="preference_graph",
                    positive=True,
                ))
            elif pref["sentiment"] == "negative":
                consequences.append(Consequence(
                    content=f"You didn't like {pref['item']} last time — heads up.",
                    domain="preference",
                    relevance=pref["strength"],
                    urgency=pref["strength"] * 0.6,
                    source="preference_graph",
                    positive=False,
                ))

        return consequences

    async def _check_time(self, query: str, answer: str) -> list[Consequence]:
        """Check time-sensitive consequences."""
        consequences = []
        q = query.lower()

        # Calendar/time keywords
        time_triggers = ["book", "schedule", "go", "visit", "drive", "travel",
                         "meet", "flight", "restaurant", "movie"]
        if not any(t in q for t in time_triggers):
            return []

        # Pull habit memories about timing
        time_memories = self.memory.recall(query, expert=MemoryExpert.HABIT, limit=2)
        for m in time_memories:
            if any(w in m.content.lower() for w in ["late", "traffic", "delay", "rushed", "tight"]):
                consequences.append(Consequence(
                    content=f"Time note — {m.content}",
                    domain="time",
                    relevance=0.70,
                    urgency=0.65,
                    source="habit_memory",
                    positive=False,
                ))

        return consequences

    async def _check_financial(self, query: str, answer: str) -> list[Consequence]:
        """Surface significant financial consequences."""
        consequences = []
        q = (query + " " + answer).lower()

        financial_triggers = ["book", "buy", "purchase", "order", "subscribe",
                               "upgrade", "flight", "hotel", "restaurant"]
        if not any(t in q for t in financial_triggers):
            return []

        # Pull decision memories about cost
        dec_memories = self.memory.recall(query, expert=MemoryExpert.DECISION, limit=2)
        for m in dec_memories:
            if any(w in m.content.lower() for w in ["expensive", "cost", "price", "budget",
                                                      "cheaper", "overspent", "worth"]):
                consequences.append(Consequence(
                    content=f"Financial note — {m.content}",
                    domain="financial",
                    relevance=0.65,
                    urgency=0.50,
                    source="decision_memory",
                    positive=False,
                ))

        return consequences

    async def _check_professional(self, query: str, answer: str) -> list[Consequence]:
        """Surface professional consequences — past incidents, patterns."""
        consequences = []
        q = query.lower()

        work_triggers = ["deploy", "push", "release", "merge", "launch", "send",
                         "publish", "ship", "present", "email", "meeting"]
        if not any(t in q for t in work_triggers):
            return []

        prof_memories = self.memory.recall(query, expert=MemoryExpert.PROFESSIONAL, limit=3)
        for m in prof_memories:
            if any(w in m.content.lower() for w in ["incident", "failed", "issue",
                                                      "problem", "outage", "rollback",
                                                      "blocked", "rejected"]):
                consequences.append(Consequence(
                    content=f"Heads up — {m.content}",
                    domain="professional",
                    relevance=m.retention_score,
                    urgency=m.emotional_weight * 0.8,
                    source="professional_memory",
                    positive=False,
                ))

        return consequences

    def _expert_to_domain(self, expert: MemoryExpert) -> str:
        return {
            MemoryExpert.PROFESSIONAL: "professional",
            MemoryExpert.RELATIONSHIP: "social",
            MemoryExpert.EMOTIONAL:    "social",
            MemoryExpert.WORLD:        "world",
            MemoryExpert.HABIT:        "habit",
            MemoryExpert.DECISION:     "financial",
            MemoryExpert.PEAK:         "preference",
        }.get(expert, "general")


class HealthProfile:
    """
    Personal health profile — allergies, intolerances, medications.
    Set once during onboarding, updated by conversation.

    Profile structure:
    {
      "peanuts":      {"severity": 0.99, "message": "You're allergic to peanuts.", "action": "Avoid entirely."},
      "bird's eye chilli": {"severity": 0.70, "message": "Bird's eye chilli bothers you.", "action": "Ask for mild."},
      "gluten":       {"severity": 0.60, "message": "You're gluten sensitive.", "action": ""},
    }
    """

    def __init__(self):
        self.profile: dict = {}
        self._load()

    def _load(self):
        from pathlib import Path
        import json
        p = Path.home() / ".jarvis" / "health_profile.json"
        if p.exists():
            try:
                self.profile = json.loads(p.read_text())
            except Exception:
                self.profile = {}

    def _save(self):
        from pathlib import Path
        import json
        p = Path.home() / ".jarvis" / "health_profile.json"
        p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps(self.profile, indent=2))

    def add(self, item: str, severity: float = 0.7,
            message: str = "", action: str = ""):
        self.profile[item.lower()] = {
            "severity": severity,
            "message":  message or f"You have a sensitivity to {item}.",
            "action":   action,
        }
        self._save()
        return f"Health note about {item} saved."

    def remove(self, item: str) -> str:
        if item.lower() in self.profile:
            del self.profile[item.lower()]
            self._save()
            return f"Removed {item} from health profile."
        return f"{item} not in health profile."

    def summary(self) -> str:
        if not self.profile:
            return "No health profile set yet."
        lines = [f"• {k}: {v['message']}" for k, v in self.profile.items()]
        return "Health profile:\n" + "\n".join(lines)


class PreferenceGraph:
    """
    Tracks what you liked and didn't across domains.
    Populated from conversation signals and explicit feedback.

    Learns from:
      "I loved that place"  → positive signal
      "That was terrible"   → negative signal
      "Never again"         → strong negative
      Returning to same place → implicit positive
    """

    def __init__(self, memory: MemoryStore):
        self.memory = memory
        self._prefs: dict = {}
        self._load()

    def _load(self):
        from pathlib import Path
        import json
        p = Path.home() / ".jarvis" / "preferences.json"
        if p.exists():
            try:
                self._prefs = json.loads(p.read_text())
            except Exception:
                self._prefs = {}

    def _save(self):
        from pathlib import Path
        import json
        p = Path.home() / ".jarvis" / "preferences.json"
        p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps(self._prefs, indent=2))

    def record(self, item: str, sentiment: str,
               strength: float = 0.7, domain: str = "general"):
        key = item.lower()
        self._prefs[key] = {
            "item":      item,
            "sentiment": sentiment,   # positive / negative / neutral
            "strength":  strength,
            "domain":    domain,
        }
        self._save()

        # Also store in memory for MoE recall
        from memory.store import Memory, MemoryExpert
        self.memory.remember(Memory(
            content=f"Preference: {sentiment} about {item}",
            expert=MemoryExpert.HABIT,
            emotional_weight=strength,
            domain_overlap=0.6,
            novelty_score=0.4,
        ))

    def get_relevant(self, query: str) -> list[dict]:
        """Return preferences relevant to this query."""
        q = query.lower()
        relevant = []
        for key, pref in self._prefs.items():
            if key in q or any(w in q for w in key.split()):
                relevant.append(pref)
        return sorted(relevant, key=lambda x: x["strength"], reverse=True)

    def detect_from_text(self, text: str) -> Optional[tuple]:
        """
        Auto-detect preference signals from natural language.
        Returns (item, sentiment, strength) or None.
        """
        t = text.lower()
        strong_positive = ["love", "amazing", "best", "favourite", "obsessed", "incredible"]
        mild_positive   = ["like", "good", "enjoyed", "nice", "decent", "not bad"]
        strong_negative = ["hate", "terrible", "awful", "never again", "disgusting", "worst"]
        mild_negative   = ["didn't like", "not great", "meh", "disappointing", "skip"]

        sentiment = None
        strength  = 0.5

        if any(w in t for w in strong_positive):
            sentiment, strength = "positive", 0.90
        elif any(w in t for w in mild_positive):
            sentiment, strength = "positive", 0.60
        elif any(w in t for w in strong_negative):
            sentiment, strength = "negative", 0.95
        elif any(w in t for w in mild_negative):
            sentiment, strength = "negative", 0.65

        return (text.strip(), sentiment, strength) if sentiment else None
