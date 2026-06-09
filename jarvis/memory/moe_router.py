"""
MoE Memory Router — Context-Aware Expert Firing

Phase 4 upgrade:
  Not just keyword matching.
  Fires experts based on:
    1. Explicit query signals (keywords)
    2. Conversation context (what was just talked about)
    3. Time of day (morning = habits/calendar, evening = reflection)
    4. Emotional state (stressed = decisions, excited = world/futures)
    5. Surroundings context (meeting = professional, home = personal)

This is what "only certain memories fire based on surroundings" means.
The context IS the environment. Memory activates like the real brain.
"""

from datetime import datetime
from memory.store import MemoryExpert
from dataclasses import dataclass
from typing import Optional


@dataclass
class Context:
    """
    Environmental context that shapes which memories fire.
    Populated from conversation state, time, emotion, location.
    """
    time_of_day:    str   = "day"       # morning/afternoon/evening/night
    emotional_state:str   = "flat"      # excited/stressed/curious/happy/flat
    recent_topics:  list  = None        # last 3 conversation topics
    location_hint:  str   = ""          # "meeting", "home", "commute", "work"
    urgency:        float = 0.5         # 0-1

    def __post_init__(self):
        if self.recent_topics is None:
            self.recent_topics = []


# ── Keyword signals ───────────────────────────────────────────────────────────
EXPERT_SIGNALS = [
    (["who is", "tell me about", "met", "person", "contact", "colleague",
      "friend", "family", "talked with", "emailed", "called", "linkedin"],
     MemoryExpert.RELATIONSHIP),

    (["work", "project", "aws", "sagemaker", "deploy", "agentcore", "sprint",
      "ticket", "code", "architecture", "bank", "pipeline", "model", "api",
      "bedrock", "strands", "job", "task", "deadline", "client", "team",
      "meeting", "standup", "pr", "github"],
     MemoryExpert.PROFESSIONAL),

    (["news", "event", "happened", "market", "stock", "nvidia", "openai",
      "anthropic", "launch", "release", "politics", "economy", "today",
      "recent", "outbreak", "announcement", "update"],
     MemoryExpert.WORLD),

    (["decided", "chose", "why did", "reason", "trade-off", "rejected",
      "picked", "went with", "because", "strategy", "plan", "decide",
      "kafka", "against", "instead", "should i", "what should"],
     MemoryExpert.DECISION),

    (["usually", "always", "routine", "prefer", "like", "every day",
      "morning", "habit", "pattern", "tend to", "typically"],
     MemoryExpert.HABIT),

    (["felt", "feeling", "excited", "stressed", "happy", "worried",
      "anxious", "mood", "energy", "tired", "motivated"],
     MemoryExpert.EMOTIONAL),
]

# ── Time-of-day → default expert priors ──────────────────────────────────────
TIME_PRIORS = {
    "morning":   [MemoryExpert.HABIT, MemoryExpert.PROFESSIONAL],   # routine + work
    "afternoon": [MemoryExpert.PROFESSIONAL, MemoryExpert.DECISION], # work + decisions
    "evening":   [MemoryExpert.EMOTIONAL, MemoryExpert.HABIT],       # reflection + routines
    "night":     [MemoryExpert.PEAK, MemoryExpert.EMOTIONAL],        # deep + reflective
}

# ── Emotional state → expert bias ────────────────────────────────────────────
EMOTION_PRIORS = {
    "stressed":  [MemoryExpert.DECISION, MemoryExpert.PROFESSIONAL],  # need solutions fast
    "excited":   [MemoryExpert.WORLD, MemoryExpert.PROFESSIONAL],     # discovery mode
    "curious":   [MemoryExpert.WORLD, MemoryExpert.DECISION],         # exploration mode
    "happy":     [MemoryExpert.RELATIONSHIP, MemoryExpert.HABIT],     # social + routine
    "flat":      [],                                                    # no bias
}

# ── Location/surroundings → expert bias ──────────────────────────────────────
LOCATION_PRIORS = {
    "meeting":   [MemoryExpert.PROFESSIONAL, MemoryExpert.RELATIONSHIP],
    "work":      [MemoryExpert.PROFESSIONAL, MemoryExpert.DECISION],
    "home":      [MemoryExpert.HABIT, MemoryExpert.EMOTIONAL],
    "commute":   [MemoryExpert.WORLD, MemoryExpert.HABIT],
    "gym":       [MemoryExpert.HABIT, MemoryExpert.EMOTIONAL],
}


class MoERouter:
    """
    Context-aware MoE router.
    Fires only the experts that make sense given:
      - What you said (keywords)
      - When you're saying it (time)
      - How you feel (emotion)
      - Where you are (surroundings)
    """

    def route(self, query: str, context: Optional[Context] = None) -> list[MemoryExpert]:
        """
        Returns ordered list of experts to query.
        Always includes PEAK — never miss a peak memory.
        """
        if context is None:
            context = self._infer_context()

        q = query.lower()
        scored: dict[MemoryExpert, float] = {}

        # ── 1. Keyword signals (highest weight) ──────────────────────────
        for signals, expert in EXPERT_SIGNALS:
            hits = sum(1 for s in signals if s in q)
            if hits > 0:
                scored[expert] = scored.get(expert, 0) + hits * 3.0

        # ── 2. Time-of-day priors (ambient context) ───────────────────────
        for i, expert in enumerate(TIME_PRIORS.get(context.time_of_day, [])):
            scored[expert] = scored.get(expert, 0) + (1.5 - i * 0.5)

        # ── 3. Emotional state bias ───────────────────────────────────────
        for i, expert in enumerate(EMOTION_PRIORS.get(context.emotional_state, [])):
            scored[expert] = scored.get(expert, 0) + (1.0 - i * 0.3)

        # ── 4. Location/surroundings bias ────────────────────────────────
        for i, expert in enumerate(LOCATION_PRIORS.get(context.location_hint, [])):
            scored[expert] = scored.get(expert, 0) + (0.8 - i * 0.2)

        # ── 5. Recent conversation topics ────────────────────────────────
        for topic in context.recent_topics[-3:]:
            for signals, expert in EXPERT_SIGNALS:
                if any(s in topic.lower() for s in signals):
                    scored[expert] = scored.get(expert, 0) + 0.5

        # Sort by score, take top 2
        ranked  = sorted(scored.items(), key=lambda x: x[1], reverse=True)
        experts = [e for e, _ in ranked[:2]]

        # Always include PEAK
        if MemoryExpert.PEAK not in experts:
            experts.append(MemoryExpert.PEAK)

        return experts

    def _infer_context(self) -> Context:
        """Infer context from time of day when no context provided."""
        hour = datetime.now().hour
        if 5 <= hour < 12:
            tod = "morning"
        elif 12 <= hour < 17:
            tod = "afternoon"
        elif 17 <= hour < 21:
            tod = "evening"
        else:
            tod = "night"
        return Context(time_of_day=tod)

    def route_and_label(self, query: str, context: Optional[Context] = None) -> dict:
        ctx     = context or self._infer_context()
        experts = self.route(query, ctx)
        return {
            "query":      query,
            "experts":    [e.value for e in experts],
            "context":    {
                "time":     ctx.time_of_day,
                "emotion":  ctx.emotional_state,
                "location": ctx.location_hint,
            },
        }
