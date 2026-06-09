"""
Mother Agent — Full orchestrator. Phase 1-4.

New in Phase 4:
  - Emotional spike detection (adapts response style)
  - Proactive engine (interrupts like a real human)
  - Clone layer integration
  - Error speech (never fails silently)
  - Natural error messages to user
"""

import asyncio
import time
import anthropic
from core.classifier import IntentClassifier, Tier, Intent
from core.confidence import ConfidenceGate
from core.router import ActionRouter
from core.models import ModelRegistry
from core.emotion import EmotionalSpikeDetector
from core.consequence import ConsequenceEngine, HealthProfile, PreferenceGraph
from core.self_eval import SelfEvalLoop
from core.goals import GoalsEngine
from core.curiosity import CuriosityEngine, SelfReflectionEngine
from core.state import BehavioralStateEngine
from memory.moe_router import Context
from core.proactive import ProactiveEngine
from memory.store import MemoryStore, Memory, MemoryExpert
from agents.personal.agent import PersonalAgent


class MotherAgent:
    def __init__(self, memory: MemoryStore, personal: PersonalAgent,
                 agents: dict, classifier: IntentClassifier,
                 confidence: ConfidenceGate, router: ActionRouter,
                 model_registry: ModelRegistry = None,
                 connector=None, clone_agent=None):
        self.memory     = memory
        self.personal   = personal
        self.agents     = agents
        self.classifier = classifier
        self.confidence = confidence
        self.router     = router
        self.models     = model_registry or ModelRegistry()
        self.connector  = connector
        self.clone      = clone_agent

        # Phase 4
        self.emotion      = EmotionalSpikeDetector()
        self.health       = HealthProfile()
        self.preferences  = PreferenceGraph(memory)
        self.consequence   = ConsequenceEngine(memory, personal, self.health)
        self.self_eval     = SelfEvalLoop(memory, personal)
        self.goals         = GoalsEngine(memory, personal)
        self.curiosity     = CuriosityEngine(memory, personal)
        self.reflection    = SelfReflectionEngine(memory, personal)
        self._turn_count   = 0
        self.state_engine  = BehavioralStateEngine()
        self._last_curious = 0
        self.proactive  = ProactiveEngine(memory, personal)

        self._thread:       list  = []
        self._followups:    list  = []
        self._last_latency: float = 0.0
        self._connect_flow        = None

    async def handle(self, utterance: str) -> str:
        t0 = time.monotonic()

        # ── Proactive check — interrupt if needed ─────────────────────────
        interrupt = await self.proactive.check(utterance, self._thread)
        if interrupt and interrupt.urgent:
            # Prepend interrupt to response like a human would
            main = await self._route(utterance)
            response = f"{interrupt.message}\n\n{main}"
            self._log(utterance, response)
            return response

        # ── Model switch ──────────────────────────────────────────────────
        if self.models.is_switch_request(utterance):
            response = self.models.switch(utterance)
            self._log(utterance, response)
            return response

        # ── Connector flow ────────────────────────────────────────────────
        if self.connector:
            if self._connect_flow:
                svc = self._connect_flow.get_pending_service(utterance)
                if svc:
                    response = self._connect_flow.continue_flow(svc, utterance)
                    self._log(utterance, response)
                    return response

            if self.connector.is_connect_request(utterance):
                svc = self.connector.extract_service(utterance)
                if svc:
                    from tools.connector import ConnectorConversation
                    self._connect_flow = ConnectorConversation(self.connector)
                    response = await self._connect_flow.start(svc)
                    self._log(utterance, response)
                    return response

            if self.connector.is_disconnect_request(utterance):
                svc = self.connector.extract_service(utterance)
                if svc:
                    response = self.connector.disconnect(svc)
                    self._log(utterance, response)
                    return response

            if "connected services" in utterance.lower() or "what's connected" in utterance.lower():
                return self.connector.status_report()

            if utterance.lower().startswith("test "):
                svc = self.connector.extract_service(utterance)
                if svc:
                    result = await self.connector.test_connection(svc)
                    return f"{svc}: {'connected ✓' if result['ok'] else 'connection issue — ' + result.get('error','check credentials')}"

        # ── Clone layer ───────────────────────────────────────────────────
        if self.clone and any(p in utterance.lower() for p in
                               ["draft as me", "write as me", "as i would", "in my voice",
                                "what would i", "predict my decision"]):
            if self.clone.is_ready():
                if "predict" in utterance.lower() or "decide" in utterance.lower():
                    options = ["option A", "option B"]  # simplified
                    result = await self.clone.predict_decision(utterance, options)
                    return result["prediction"]
                else:
                    return await self.clone.draft_as_user(utterance)
            else:
                return self.clone.readiness_message()

        # ── Main routing ──────────────────────────────────────────────────
        response = await self._route(utterance)

        # Non-urgent proactive note — append naturally
        if interrupt:
            response += f"\n\n(By the way — {interrupt.message})"

        # ── Self-eval loop (async, never blocks response) ────────────────
        self._turn_count += 1
        asyncio.create_task(self._background_eval(utterance, response))

        # ── Goal detection ────────────────────────────────────────────────
        if any(p in utterance.lower() for p in ["i want", "i need", "my goal", "i'm trying", "working toward"]):
            asyncio.create_task(self._detect_goal(utterance))

        # ── Curiosity gap (natural moments only) ─────────────────────────
        turns_since_curious = self._turn_count - self._last_curious
        if self.curiosity.should_ask_now(self._turn_count, turns_since_curious):
            gap = self.curiosity.get_next_gap()
            if gap:
                self._last_curious = self._turn_count
                response = response + f"\n\n{gap[1]}"

        # ── Goal alignment check ──────────────────────────────────────────
        alignment = await self.goals.check_alignment(utterance)
        if alignment:
            response = response + f"\n\n(Goal note: {alignment})"

        # ── Consequence reasoning — what happens after this answer?
        try:
            from memory.moe_router import Context
            import datetime
            hour = datetime.datetime.now().hour
            tod  = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening" if hour < 21 else "night"
            ctx  = Context(time_of_day=tod, emotional_state=state.label if hasattr(state,"label") else "flat")
            consequences = await self.consequence.reason(utterance, response, ctx)
            if consequences:
                response = self.consequence.format(consequences, response)

            # Auto-detect preference signals
            pref = self.preferences.detect_from_text(utterance)
            if pref and pref[1]:
                self.preferences.record(pref[0][:50], pref[1], pref[2])
        except Exception:
            pass  # consequence engine never blocks main response

        self._log(utterance, response)
        self._last_latency = round((time.monotonic() - t0) * 1000, 1)
        return response

    async def _route(self, utterance: str) -> str:
        """Route with emotion detection + error speech."""
        # Detect emotional state — adapt response style
        state = self.emotion.detect(utterance)
        emotion_instruction = self.emotion.adapt_response_style(state)

        intent = self.classifier.classify(utterance)
        gate   = self.confidence.evaluate(intent)

        # Parallel memory prefetch
        memory_task = asyncio.create_task(self._async_recall(utterance, state)) \
                      if intent.tier >= Tier.ONE else None

        try:
            if intent.tier == Tier.ZERO:
                return await self.router.execute(intent)

            elif intent.tier == Tier.ONE:
                memories = await memory_task if memory_task else []
                if memories:
                    return self._format_memories(memories)
                return await self._call_small(intent, [], emotion_instruction)

            elif intent.tier == Tier.TWO:
                memories = await memory_task if memory_task else []
                if gate.escalate:
                    return await self._call_large(intent, memories, emotion_instruction)
                return await self._call_small(intent, memories, emotion_instruction)

            else:
                memories = await memory_task if memory_task else []
                return await self._call_large(intent, memories, emotion_instruction)

        except anthropic.APIConnectionError:
            return "I'm having trouble reaching the AI service right now. Check your internet connection and I'll retry."
        except anthropic.RateLimitError:
            return "Hit the rate limit on the AI API. Give me a moment and try again."
        except anthropic.AuthenticationError:
            return "There's an issue with the API key. Check your ANTHROPIC_API_KEY environment variable."
        except Exception as e:
            err = str(e).lower()
            if "connection" in err or "network" in err or "timeout" in err:
                return "Can't reach the server right now. Check your connection."
            if "api" in err or "key" in err or "auth" in err:
                return f"API authentication issue with the model. Details: {str(e)[:80]}"
            return f"Something went wrong: {str(e)[:100]}. Try rephrasing or say 'status' to check the system."

    async def _call_small(self, intent: Intent, memories: list,
                           emotion_hint: str = "") -> str:
        system = self.personal.get_system_prompt()
        learnings = self.memory.get_top_learnings(n=3)
        if learnings:
            system += f"\n\n{learnings}"
        if emotion_hint:
            system += f"\n\nTONE: {emotion_hint}"
        state_style = self.state_engine.get_response_style()
        if state_style:
            system += f"\n\nSTATE: {state_style}"

        mem_ctx = self._memories_to_context(memories)
        prompt  = intent.entities.get("prompt", intent.raw) + mem_ctx
        return await self.models.call_small(system, prompt)

    async def _call_large(self, intent: Intent, memories: list,
                           emotion_hint: str = "") -> str:
        system = self.personal.get_system_prompt()
        learnings = self.memory.get_top_learnings(n=5)
        if learnings:
            system += f"\n\n{learnings}"
        if emotion_hint:
            system += f"\n\nTONE: {emotion_hint}"

        mem_ctx  = self._memories_to_context(memories)
        prompt   = intent.entities.get("prompt", intent.raw) + mem_ctx
        messages = list(self._thread[-8:]) + [{"role": "user", "content": prompt}]
        return await self.models.call_large(system, messages)

    async def _async_recall(self, query: str, emotional_state=None) -> list:
        import datetime
        hour = datetime.datetime.now().hour
        tod  = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening" if hour < 21 else "night"
        ctx  = Context(
            time_of_day=tod,
            emotional_state=emotional_state.label if emotional_state else "flat",
            recent_topics=[m["content"][:40] for m in self._thread[-6:] if m.get("role")=="user"],
        )
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None, lambda: self.memory.recall_moe(query, limit=4, context=ctx)
        )

    def _memories_to_context(self, memories: list) -> str:
        if not memories:
            return ""
        ctx = "\n\nFrom memory:\n"
        for m in memories[:4]:
            ctx += f"• [{m.expert.value}] {m.content}\n"
        return ctx

    def _format_memories(self, memories: list) -> str:
        if len(memories) == 1:
            return memories[0].content
        return "\n".join(f"• {m.content}" for m in memories[:4])

    async def _background_eval(self, query: str, answer: str):
        """Runs async after response — never blocks."""
        try:
            followup = await self.self_eval.process(query, answer)
            if followup:
                # Store for next natural moment to surface
                self.proactive.open_thread(
                    context=f"Follow-up: {followup}",
                    keywords=query.lower().split()[:3],
                )
            # Log for self-reflection
            intent = self.classifier.classify(query)
            self.reflection.log_interaction(
                query, answer, intent.tier.name,
                self._last_latency,
                had_memory=bool(self.memory.recall_moe(query, limit=1)),
                had_consequence=False,
            )
        except Exception:
            pass

    async def _detect_goal(self, utterance: str):
        """Auto-detect and store goals from conversation."""
        try:
            import anthropic as _ant
            client = _ant.Anthropic()
            msg = client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=100,
                messages=[{"role":"user","content":
                    f"Extract the goal from: '{utterance}'. "
                    f"Reply as JSON: {{"goal": "specific goal", "domain": "career/health/financial/personal/technical"}}"
                }]
            )
            raw = msg.content[0].text.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1].lstrip("json").strip()
            import json
            d = json.loads(raw)
            if d.get("goal"):
                self.goals.add_goal(d["goal"], "inferred", d.get("domain","general"))
        except Exception:
            pass

    def _log(self, utterance: str, response: str):
        self._thread.append({"role": "user",      "content": utterance})
        self._thread.append({"role": "assistant",  "content": response})
        if len(self._thread) > 40:
            self._thread = self._thread[-40:]
        self.memory.remember(Memory(
            content=f"Q: {utterance[:80]}",
            expert=MemoryExpert.HABIT,
            novelty_score=0.2, emotional_weight=0.2,
        ))

    def _check_followups(self, utterance: str) -> str:
        t = utterance.lower()
        for f in list(self._followups):
            if any(kw in t for kw in f.get("keywords", [])):
                self._followups.remove(f)
                return f"Handling: {f['action']}"
        return ""

    def add_followup(self, action: str, keywords: list):
        self._followups.append({"action": action, "keywords": keywords})

    def latency_ms(self) -> float:
        return self._last_latency

    async def dispatch_parallel(self, tasks: dict) -> dict:
        async def run(name, prompt):
            agent = self.agents.get(name)
            if agent and hasattr(agent, "handle"):
                return name, await agent.handle(prompt)
            return name, ""
        results = await asyncio.gather(*[run(n, p) for n, p in tasks.items()], return_exceptions=True)
        return {n: r for n, r in results if isinstance(r, str)}
