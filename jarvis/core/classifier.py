"""
Intent Classifier — Cost gate. LLM is last resort, not first instinct.

Tier 0: Deterministic (free)       → rule match
Tier 1: Memory lookup (near free)  → agentmem recall
Tier 2: Small model (cheap)        → Ollama/Phi-3
Tier 3: Full LLM (rare, <5%)       → Claude Sonnet
"""

import re
from dataclasses import dataclass
from enum import IntEnum
from typing import Optional


class Tier(IntEnum):
    ZERO  = 0
    ONE   = 1
    TWO   = 2
    THREE = 3


@dataclass
class Intent:
    tier:       Tier
    action:     str
    entities:   dict
    confidence: float
    raw:        str


# ── Tier 0 patterns — zero cost ───────────────────────────────────────────────
T0 = [
    (r"\bset (a )?timer\b",                              "set_timer"),
    (r"\b(open|play|launch)\s+\w+",                      "open_app"),
    (r"\bwhat.*(time|hour)\b|\btime is it",              "get_time"),
    (r"\bweather\b",                                     "get_weather"),
    (r"\bremind me\b",                                   "set_reminder"),
    (r"\b(call|ring|phone)\s+\w+",                       "make_call"),
    (r"\bplay\s+.+",                                     "play_media"),
    (r"\b(stop|pause|cancel|quiet)\b",                   "stop_action"),
    (r"\b(bye|goodbye|see you|that.?s all)\b",           "end_session"),
    (r"\bnavigate|directions to\b",                      "navigate"),
    (r"\bvolume (up|down|\d+)\b",                        "set_volume"),
]

# ── Tier 1 signals — memory lookup ────────────────────────────────────────────
T1_SIGNALS = [
    "remember", "recall", "last time", "previously", "before",
    "what did", "when did", "who is", "tell me about", "what was",
    "do you know", "have i", "did i", "what's my", "you said",
    "we talked", "last week", "yesterday", "earlier",
]

# ── Tier 3 signals — complex, full LLM ───────────────────────────────────────
T3_SIGNALS = [
    "analyze", "strategy", "explain why", "think through",
    "help me decide", "what should i", "detailed plan", "research",
    "compare", "write a report", "draft", "summarize this document",
    "pros and cons", "evaluate", "forecast",
]

# ── Action → domain mapping (for interruption logic) ─────────────────────────
ACTION_DOMAIN = {
    "get_time":    "utility",
    "get_weather": "utility",
    "set_timer":   "utility",
    "make_call":   "personal",
    "play_media":  "personal",
    "navigate":    "personal",
    "memory_lookup": "knowledge",
    "llm_reasoning": "complex",
    "small_model":   "general",
}


class IntentClassifier:
    def __init__(self, personal_agent=None):
        self.personal = personal_agent

    def classify(self, text: str) -> Intent:
        t = text.lower().strip()

        # Tier 0 — deterministic
        for pattern, action in T0:
            m = re.search(pattern, t)
            if m:
                return Intent(Tier.ZERO, action,
                              {"raw": text, "match": m.group()}, 1.0, text)

        # Tier 1 — memory lookup
        if any(sig in t for sig in T1_SIGNALS):
            return Intent(Tier.ONE, "memory_lookup",
                          {"query": text}, 0.88, text)

        # Tier 3 — complex reasoning
        if any(sig in t for sig in T3_SIGNALS):
            return Intent(Tier.THREE, "llm_reasoning",
                          {"prompt": text}, 0.92, text)

        # Tier 2 — default, small model
        return Intent(Tier.TWO, "small_model",
                      {"prompt": text}, 0.72, text)

    def get_domain(self, intent: Intent) -> str:
        return ACTION_DOMAIN.get(intent.action, "general")
