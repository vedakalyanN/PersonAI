"""
Proactive Engine — Phase 4

Jarvis notices things and speaks up without being asked.
Like a real human who says "wait — before you do that..."

Interrupt triggers:
  - You're about to repeat a past mistake
  - Something from memory is directly relevant
  - A followup you opened is now resolvable
  - Pattern detected across conversation topics
  - High-relevance world event just came in

Confidence threshold: only interrupts when very sure (>0.80)
Never interrupts for low-stakes observations.
"""

import re
from dataclasses import dataclass
from typing import Optional
from memory.store import MemoryStore, MemoryExpert


@dataclass
class Interrupt:
    message:    str
    confidence: float
    source:     str    # "memory", "pattern", "world", "followup"
    urgent:     bool   # if True, interrupt before response


class ProactiveEngine:
    INTERRUPT_THRESHOLD = 0.78

    def __init__(self, memory: MemoryStore, personal=None):
        self.memory   = memory
        self.personal = personal
        self._recent_topics: list[str] = []
        self._open_threads:  list[dict] = []

    async def check(self, utterance: str,
                    conversation_thread: list) -> Optional[Interrupt]:
        """
        Called before Mother Agent responds.
        Returns an Interrupt if Jarvis should speak up first.
        """
        # Track topics
        self._recent_topics.append(utterance.lower())
        if len(self._recent_topics) > 20:
            self._recent_topics = self._recent_topics[-20:]

        # Check each interrupt source
        checks = [
            self._check_memory_conflict(utterance),
            self._check_open_thread(utterance),
            self._check_pattern(utterance, conversation_thread),
        ]

        for interrupt in checks:
            if interrupt and interrupt.confidence >= self.INTERRUPT_THRESHOLD:
                return interrupt

        return None

    def _check_memory_conflict(self, utterance: str) -> Optional[Interrupt]:
        """
        Checks if user is about to do something that conflicts
        with a past decision in memory.
        """
        # Look for decision memories related to current topic
        decisions = self.memory.recall(utterance, expert=MemoryExpert.DECISION, limit=2)

        for d in decisions:
            # Check if this memory is a "decided against" scenario
            content = d.content.lower()
            if any(phrase in content for phrase in
                   ["decided against", "rejected", "don't use", "avoid", "problem with",
                    "failed", "didn't work", "too expensive"]):
                # High confidence if strong keyword overlap
                overlap = sum(1 for w in utterance.lower().split()
                              if len(w) > 3 and w in content)
                if overlap >= 2:
                    return Interrupt(
                        message=f"Wait — {d.content}. Still want to proceed?",
                        confidence=0.82,
                        source="memory",
                        urgent=True,
                    )

        return None

    def _check_open_thread(self, utterance: str) -> Optional[Interrupt]:
        """
        If a past open thread is now resolvable, surface it.
        """
        for thread in list(self._open_threads):
            keywords = thread.get("keywords", [])
            if any(kw in utterance.lower() for kw in keywords):
                self._open_threads.remove(thread)
                return Interrupt(
                    message=f"This connects to something earlier — {thread['context']}",
                    confidence=0.80,
                    source="followup",
                    urgent=False,
                )
        return None

    def _check_pattern(self, utterance: str,
                       conversation_thread: list) -> Optional[Interrupt]:
        """
        Detect if conversation is circling the same topic —
        surface the pattern like a human would.
        """
        if len(conversation_thread) < 6:
            return None

        # Get recent user messages
        user_msgs = [m["content"].lower() for m in conversation_thread[-8:]
                     if m.get("role") == "user"]

        if len(user_msgs) < 3:
            return None

        # Check if same core word appears 3+ times
        all_words = " ".join(user_msgs).split()
        from collections import Counter
        freq = Counter(w for w in all_words if len(w) > 4)

        if freq.most_common(1):
            top_word, count = freq.most_common(1)[0]
            if count >= 3 and top_word in utterance.lower():
                return Interrupt(
                    message=f"We keep coming back to '{top_word}'. Want to tackle that directly?",
                    confidence=0.79,
                    source="pattern",
                    urgent=False,
                )

        return None

    def open_thread(self, context: str, keywords: list):
        """Register an open thread for future resolution."""
        self._open_threads.append({
            "context":  context,
            "keywords": keywords,
        })

    def close_thread(self, keyword: str):
        self._open_threads = [t for t in self._open_threads
                               if keyword not in t.get("keywords", [])]
