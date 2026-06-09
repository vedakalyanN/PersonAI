"""
Emotional Spike Detector — Phase 4

Monitors tone of user input in real-time.
When excitement/stress detected → raises memory weight automatically.
Jarvis adapts response style to match energy level.

Signals:
  Text-based: punctuation, caps, word patterns
  Voice-based: speaking pace from Whisper timestamps (future)
"""

import re
from dataclasses import dataclass


@dataclass
class EmotionalState:
    valence:   float   # -1.0 (negative) to +1.0 (positive)
    arousal:   float   # 0.0 (calm) to 1.0 (excited/stressed)
    label:     str     # "excited", "stressed", "curious", "flat", "happy"
    memory_boost: float  # multiplier for memory retention score


# Word pattern → emotion mapping
EXCITED_SIGNALS   = ["!", "amazing", "incredible", "wow", "mind blown", "love", "yes!", "let's go",
                      "genius", "brilliant", "exactly", "finally", "this is it", "perfect"]
STRESSED_SIGNALS  = ["urgent", "asap", "deadline", "problem", "issue", "broken", "failed",
                      "can't", "won't", "stuck", "help", "crisis", "critical", "immediately"]
CURIOUS_SIGNALS   = ["how", "why", "what if", "wonder", "interesting", "tell me more",
                      "explain", "curious", "fascinating", "really?", "i see"]
HAPPY_SIGNALS     = ["great", "thanks", "awesome", "good", "nice", "appreciate", "happy",
                      "glad", "wonderful", "excellent", "love it"]
NEGATIVE_SIGNALS  = ["bad", "wrong", "don't", "stop", "terrible", "awful",
                      "disappointed", "frustrated", "annoyed", "confused"]


class EmotionalSpikeDetector:

    def detect(self, text: str) -> EmotionalState:
        t = text.lower()
        words = set(re.findall(r'\b\w+\b', t))

        excited_score  = sum(1 for s in EXCITED_SIGNALS  if s in t)
        stressed_score = sum(1 for s in STRESSED_SIGNALS if s in t)
        curious_score  = sum(1 for s in CURIOUS_SIGNALS  if s in t)
        happy_score    = sum(1 for s in HAPPY_SIGNALS    if s in t)
        negative_score = sum(1 for s in NEGATIVE_SIGNALS if s in t)

        # Punctuation signals
        exclamations = text.count("!")
        questions    = text.count("?")
        caps_words   = sum(1 for w in text.split() if w.isupper() and len(w) > 2)

        excited_score  += exclamations * 0.5 + caps_words * 0.3
        curious_score  += questions * 0.5
        stressed_score += caps_words * 0.2

        # Determine dominant emotion
        scores = {
            "excited":  excited_score,
            "stressed": stressed_score,
            "curious":  curious_score,
            "happy":    happy_score,
            "negative": negative_score,
            "flat":     0.1,  # baseline
        }

        label   = max(scores, key=scores.get)
        arousal = min((max(scores.values()) / 3.0), 1.0)

        valence = 1.0 if label in ("excited","happy","curious") else \
                 -0.5 if label in ("stressed","negative") else 0.0

        # Memory boost — high arousal = remember this more
        memory_boost = 1.0 + (arousal * 0.5)  # 1.0x to 1.5x

        return EmotionalState(
            valence=round(valence, 2),
            arousal=round(arousal, 2),
            label=label,
            memory_boost=round(memory_boost, 2),
        )

    def adapt_response_style(self, state: EmotionalState) -> str:
        """
        Returns style instruction injected into system prompt.
        Jarvis matches user energy.
        """
        if state.label == "excited":
            return "User is excited. Match energy. Be enthusiastic but focused."
        if state.label == "stressed":
            return "User seems stressed. Be calm, direct, action-first. No preamble."
        if state.label == "curious":
            return "User is curious. Go deeper. Offer connections they haven't seen."
        if state.label == "happy":
            return "User is happy. Keep it warm and brief."
        if state.label == "negative":
            return "User seems frustrated. Acknowledge first, then solve."
        return "Keep response natural and balanced."
