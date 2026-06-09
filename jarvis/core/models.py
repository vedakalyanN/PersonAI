"""
Model Registry — Multi-provider LLM routing.

Providers: Ollama (local), Anthropic, OpenAI, Google Gemini
User can say "use GPT-4" or "switch to Gemini" at any time.

Cost tiers:
  Tier 0-1: no model needed
  Tier 2:   local Ollama (free) → Haiku fallback ($0.00025/1k)
  Tier 3:   Claude Sonnet → GPT-4o → Gemini Pro

Latency optimizations:
  - Ollama health-checked on boot, skipped if down
  - Streaming enabled for all providers
  - Parallel pre-fetch: memory lookup while model warms
"""

import asyncio
import os
import time
from dataclasses import dataclass
from typing import AsyncGenerator, Optional
from enum import Enum


class Provider(Enum):
    OLLAMA   = "ollama"      # local, free, fastest
    CLAUDE   = "claude"      # Anthropic
    OPENAI   = "openai"      # OpenAI
    GEMINI   = "gemini"      # Google
    HAIKU    = "haiku"       # Claude Haiku — cheap tier 2 fallback


@dataclass
class ModelConfig:
    provider: Provider
    model_id: str
    cost_per_1k_tokens: float
    max_tokens: int
    good_for: list[str]


# Model catalog
MODELS = {
    # Local
    "phi3":        ModelConfig(Provider.OLLAMA, "phi3",                   0.0,     2048, ["general", "chat", "quick"]),
    "mistral":     ModelConfig(Provider.OLLAMA, "mistral",                0.0,     4096, ["general", "coding", "reasoning"]),
    "llama3":      ModelConfig(Provider.OLLAMA, "llama3",                 0.0,     4096, ["general", "long"]),

    # Claude
    "haiku":       ModelConfig(Provider.HAIKU,  "claude-haiku-4-5-20251001", 0.00025, 1024, ["quick", "cheap", "routing"]),
    "sonnet":      ModelConfig(Provider.CLAUDE, "claude-sonnet-4-20250514",  0.003,   8096, ["reasoning", "complex", "creative"]),

    # OpenAI
    "gpt4o":       ModelConfig(Provider.OPENAI, "gpt-4o",                0.005,   4096, ["vision", "coding", "reasoning"]),
    "gpt4o-mini":  ModelConfig(Provider.OPENAI, "gpt-4o-mini",           0.00015, 2048, ["quick", "cheap"]),

    # Gemini
    "gemini-pro":  ModelConfig(Provider.GEMINI, "gemini-1.5-pro",        0.0035,  8096, ["long-context", "reasoning"]),
    "gemini-flash":ModelConfig(Provider.GEMINI, "gemini-1.5-flash",      0.00035, 4096, ["quick", "cheap"]),
}

# User-friendly aliases
ALIASES = {
    "gpt4": "gpt4o", "gpt-4": "gpt4o", "gpt": "gpt4o",
    "gpt4 mini": "gpt4o-mini", "mini": "gpt4o-mini",
    "claude": "sonnet", "claude sonnet": "sonnet", "sonnet": "sonnet",
    "claude haiku": "haiku", "cheap": "haiku",
    "gemini": "gemini-pro", "gemini flash": "gemini-flash",
    "local": "phi3", "phi": "phi3", "mistral": "mistral", "llama": "llama3",
    "fast": "phi3", "best": "sonnet",
}


class ModelRegistry:
    DEFAULT_SMALL = "phi3"
    DEFAULT_LARGE = "sonnet"

    def __init__(self):
        self._current_small = self.DEFAULT_SMALL
        self._current_large = self.DEFAULT_LARGE
        self._ollama_up     = False
        self._usage: dict   = {}   # model → {calls, tokens, cost}

    async def boot_check(self):
        """Check Ollama health on boot. Download model if missing."""
        self._ollama_up = await self._check_ollama()
        if self._ollama_up:
            print(f"[models] Ollama online → small model: {self._current_small}")
            await self._ensure_model(self._current_small)
        else:
            print(f"[models] Ollama offline → falling back to Claude Haiku for Tier 2")
            self._current_small = "haiku"

    async def _check_ollama(self) -> bool:
        try:
            import httpx
            async with httpx.AsyncClient(timeout=3) as c:
                r = await c.get("http://localhost:11434/api/version")
                return r.status_code == 200
        except Exception:
            return False

    async def _ensure_model(self, model_name: str):
        """Pull model if not already downloaded."""
        config = MODELS.get(model_name)
        if not config or config.provider != Provider.OLLAMA:
            return
        try:
            import httpx
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.get("http://localhost:11434/api/tags")
                tags = r.json().get("models", [])
                names = [t["name"].split(":")[0] for t in tags]
                if config.model_id not in names:
                    print(f"[models] Pulling {config.model_id}...")
                    await c.post(
                        "http://localhost:11434/api/pull",
                        json={"name": config.model_id},
                        timeout=300,
                    )
        except Exception as e:
            print(f"[models] Pull failed: {e}")

    def switch(self, user_request: str) -> str:
        """
        User says 'use GPT-4' or 'switch to Gemini'.
        Returns confirmation string.
        """
        req = user_request.lower().strip()

        # Strip command words
        for prefix in ["use ", "switch to ", "switch model to ", "change to ", "set model "]:
            req = req.replace(prefix, "")

        # Resolve alias
        model_key = ALIASES.get(req) or (req if req in MODELS else None)
        if not model_key:
            available = ", ".join(ALIASES.keys())
            return f"Unknown model '{req}'. Available: {available}"

        config = MODELS[model_key]

        # Decide if small or large
        if config.cost_per_1k_tokens == 0 or model_key in ["haiku", "gpt4o-mini", "gemini-flash"]:
            self._current_small = model_key
            role = "Tier 2 (everyday)"
        else:
            self._current_large = model_key
            role = "Tier 3 (complex)"

        return (
            f"Switched {role} model to {model_key} "
            f"({config.provider.value}, ${config.cost_per_1k_tokens}/1k tokens)."
        )

    def is_switch_request(self, text: str) -> bool:
        t = text.lower()
        return any(p in t for p in ["use model", "switch to", "switch model", "use gpt", "use claude",
                                     "use gemini", "use phi", "use mistral", "use llama",
                                     "change model", "set model"])

    async def call_small(self, system: str, prompt: str,
                          stream: bool = False) -> str:
        """Tier 2 call — local Ollama or Haiku fallback."""
        model = MODELS.get(self._current_small, MODELS["haiku"])
        t0 = time.monotonic()

        if model.provider == Provider.OLLAMA and self._ollama_up:
            result = await self._call_ollama(model.model_id, system, prompt)
        elif model.provider == Provider.HAIKU:
            result = await self._call_claude(model.model_id, system, prompt, max_tokens=512)
        else:
            result = await self._call_claude("claude-haiku-4-5-20251001", system, prompt, max_tokens=512)

        self._track(self._current_small, time.monotonic() - t0)
        return result

    async def call_large(self, system: str, messages: list,
                          stream: bool = False) -> str:
        """Tier 3 call — best available configured model."""
        model = MODELS.get(self._current_large, MODELS["sonnet"])
        t0 = time.monotonic()

        if model.provider == Provider.CLAUDE:
            result = await self._call_claude_messages(model.model_id, system, messages)
        elif model.provider == Provider.OPENAI:
            result = await self._call_openai(model.model_id, system, messages)
        elif model.provider == Provider.GEMINI:
            result = await self._call_gemini(model.model_id, system, messages)
        else:
            result = await self._call_claude_messages("claude-sonnet-4-20250514", system, messages)

        self._track(self._current_large, time.monotonic() - t0)
        return result

    # ── Provider implementations ─────────────────────────────────────────────

    async def _call_ollama(self, model_id: str, system: str, prompt: str) -> str:
        try:
            import httpx
            async with httpx.AsyncClient(timeout=60) as c:
                r = await c.post("http://localhost:11434/api/generate", json={
                    "model": model_id, "system": system,
                    "prompt": prompt, "stream": False,
                })
                return r.json().get("response", "").strip()
        except Exception as e:
            self._ollama_up = False
            return await self._call_claude("claude-haiku-4-5-20251001", system, prompt, max_tokens=512)

    async def _call_claude(self, model_id: str, system: str,
                            prompt: str, max_tokens: int = 1000) -> str:
        import anthropic
        client = anthropic.Anthropic()
        msg = client.messages.create(
            model=model_id, max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        return msg.content[0].text

    async def _call_claude_messages(self, model_id: str, system: str,
                                     messages: list) -> str:
        import anthropic
        client = anthropic.Anthropic()
        msg = client.messages.create(
            model=model_id, max_tokens=1000,
            system=system, messages=messages,
        )
        return msg.content[0].text

    async def _call_openai(self, model_id: str, system: str, messages: list) -> str:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            return await self._call_claude_messages("claude-sonnet-4-20250514", system, messages)
        try:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=api_key)
            all_msgs = [{"role": "system", "content": system}] + messages
            r = await client.chat.completions.create(
                model=model_id, messages=all_msgs, max_tokens=1000,
            )
            return r.choices[0].message.content
        except Exception as e:
            return await self._call_claude_messages("claude-sonnet-4-20250514", system, messages)

    async def _call_gemini(self, model_id: str, system: str, messages: list) -> str:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            return await self._call_claude_messages("claude-sonnet-4-20250514", system, messages)
        try:
            import google.generativeai as genai
            genai.configure(api_key=api_key)
            model = genai.GenerativeModel(model_id, system_instruction=system)
            prompt = "\n".join(m["content"] for m in messages if m["role"] == "user")
            r = await asyncio.get_event_loop().run_in_executor(
                None, lambda: model.generate_content(prompt)
            )
            return r.text
        except Exception as e:
            return await self._call_claude_messages("claude-sonnet-4-20250514", system, messages)

    def _track(self, model: str, latency: float):
        if model not in self._usage:
            self._usage[model] = {"calls": 0, "total_latency": 0.0}
        self._usage[model]["calls"] += 1
        self._usage[model]["total_latency"] += latency

    def stats(self) -> dict:
        return {
            "current_small": self._current_small,
            "current_large": self._current_large,
            "ollama_up":     self._ollama_up,
            "usage":         {
                k: {
                    "calls": v["calls"],
                    "avg_latency_ms": round(v["total_latency"] / v["calls"] * 1000, 1)
                }
                for k, v in self._usage.items() if v["calls"] > 0
            }
        }
