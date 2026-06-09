"""
World Awareness Agent — Monitors the world, filters to what matters to YOU.

Sources: RSS feeds (free), scored against your identity vector.
Score < 0.4  → discard
Score 0.4-0.7 → daily digest
Score > 0.7  → immediate alert
Score > 0.9  → interrupt
"""

import asyncio
import json
from datetime import datetime
from memory.store import MemoryStore, Memory, MemoryExpert
from agents.personal.agent import PersonalAgent


# Free RSS sources — no API key needed
RSS_SOURCES = [
    ("https://feeds.bbci.co.uk/news/technology/rss.xml",    "tech"),
    ("https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "science"),
    ("https://feeds.bbci.co.uk/news/health/rss.xml",        "health"),
    ("https://feeds.bbci.co.uk/news/business/rss.xml",      "business"),
    ("https://www.reutersagency.com/feed/?taxonomy=best-topics&post_type=best", "world"),
]


class WorldAgent:
    def __init__(self, memory: MemoryStore, personal: PersonalAgent):
        self.memory   = memory
        self.personal = personal
        self._digest_queue: list = []

    async def handle(self, query: str) -> str:
        memories = self.memory.recall(query, expert=MemoryExpert.WORLD, limit=3)
        if memories:
            return "\n".join(f"• {m.content}" for m in memories)
        return "No relevant world events found in memory. Checking live sources..."

    async def check_and_alert(self, mother=None) -> list[str]:
        """
        Pull headlines, score against identity vector, queue or alert.
        Called on boot and by nightly scheduler.
        """
        alerts = []
        watch = self.personal.get("watch_topics", [])
        interests = self.personal.get("interests", [])
        all_keywords = [w.lower() for w in watch + interests]

        headlines = await self._fetch_headlines()

        for h in headlines:
            score = self._score(h["title"] + " " + h.get("summary", ""), all_keywords)
            h["relevance"] = score

            if score > 0.9:
                msg = f"⚡ {h['title']}"
                alerts.append(msg)
                self._store(h, score)

            elif score > 0.7:
                msg = f"📌 {h['title']}"
                alerts.append(msg)
                self._store(h, score)

            elif score > 0.4:
                self._digest_queue.append(h)
                self._store(h, score)

        return alerts

    def get_digest(self) -> str:
        """Returns morning digest from queued items."""
        if not self._digest_queue:
            return "Nothing in the digest queue."
        items = sorted(self._digest_queue, key=lambda x: x.get("relevance", 0), reverse=True)[:5]
        self._digest_queue.clear()
        lines = [f"• {i['title']}" for i in items]
        return "Your morning digest:\n" + "\n".join(lines)

    def _score(self, text: str, keywords: list) -> float:
        """
        Simple keyword overlap relevance scoring.
        In production: replace with small model classification.
        """
        if not keywords:
            return 0.3
        text_lower = text.lower()
        hits = sum(1 for kw in keywords if kw in text_lower)
        return min(hits / max(len(keywords) * 0.3, 1), 1.0)

    async def _fetch_headlines(self) -> list[dict]:
        """Fetch from RSS. Falls back gracefully if network fails."""
        headlines = []
        try:
            import httpx
            import xml.etree.ElementTree as ET
            async with httpx.AsyncClient(timeout=10) as client:
                for url, category in RSS_SOURCES[:2]:  # limit on boot
                    try:
                        r = await client.get(url)
                        root = ET.fromstring(r.text)
                        for item in root.findall(".//item")[:5]:
                            title = item.findtext("title", "")
                            link  = item.findtext("link", "")
                            desc  = item.findtext("description", "")
                            if title:
                                headlines.append({
                                    "title": title, "url": link,
                                    "summary": desc[:200], "category": category,
                                    "fetched_at": datetime.now().isoformat(),
                                })
                    except Exception:
                        continue
        except ImportError:
            pass
        return headlines

    def _store(self, headline: dict, score: float):
        self.memory.remember(Memory(
            content=f"[World] {headline['title']}",
            expert=MemoryExpert.WORLD,
            emotional_weight=min(score, 0.8),
            domain_overlap=score,
            novelty_score=0.8,
            tags=[headline.get("category", "news")],
        ))
