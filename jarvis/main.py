"""
JARVIS — Personal AI OS — Phase 1+2+3

Full boot:
  Memory (MoE) → Personal Agent → Model Registry (Ollama health check)
  → Universal Connector → Tools (Gmail/Calendar) → All Agents
  → Teacher Loop → Morning Brief → Voice Interface
"""

import asyncio
import os
from pathlib import Path

from agents.mother.orchestrator  import MotherAgent
from agents.personal.agent       import PersonalAgent
from agents.world.agent          import WorldAgent
from agents.relationship.agent   import RelationshipAgent
from agents.life.agent           import LifeAgent
from agents.communication.agent  import CommunicationAgent
from agents.futures.agent        import FuturesAgent
from agents.browser.agent        import BrowserAgent
from memory.store                import MemoryStore
from core.classifier             import IntentClassifier
from core.confidence             import ConfidenceGate
from core.router                 import ActionRouter
from core.models                 import ModelRegistry
from scheduler.teacher           import TeacherLoop
from voice.listener              import VoiceListener
from voice.speaker               import Speaker
from tools.connector             import UniversalConnector, ConnectorConversation
from tools.morning_brief         import MorningBrief


async def boot():
    print("\n" + "="*55)
    print("  JARVIS — Personal AI OS")
    print("  agentmem + loopforge + multi-model")
    print("="*55 + "\n")

    # ── Core ───────────────────────────────────────────────
    memory   = MemoryStore()
    personal = PersonalAgent(memory)
    if not personal.is_initialized():
        await personal.onboard()

    # ── Model Registry (Phase 2) ───────────────────────────
    models = ModelRegistry()
    await models.boot_check()   # Ollama health check + pull if needed

    # ── Universal Connector (Phase 3) ──────────────────────
    connector = UniversalConnector()
    print(f"[connectors] {len(connector.list_connected())} service(s) connected")

    # ── Google Tools (auto-connect if credentials exist) ───
    gmail = calendar = None
    if (Path.home() / ".jarvis" / "gmail_credentials.json").exists():
        try:
            from tools.gmail.tool    import GmailTool
            from tools.calendar.tool import CalendarTool
            gmail    = GmailTool();    gmail.connect()
            calendar = CalendarTool(); calendar.connect()
        except Exception as e:
            print(f"[tools] Google tools: {e}")

    # ── Agents ─────────────────────────────────────────────
    world_agent = WorldAgent(memory, personal)
    life_agent  = LifeAgent(memory, personal, calendar=calendar, gmail=gmail)

    agents = {
        "world":         world_agent,
        "relationship":  RelationshipAgent(memory, personal),
        "life":          life_agent,
        "communication": CommunicationAgent(memory, personal),
        "futures":       FuturesAgent(memory, personal),
        "browser":       BrowserAgent(memory, personal),
    }

    # ── Mother orchestrator ────────────────────────────────
    classifier = IntentClassifier(personal)
    confidence = ConfidenceGate()
    router     = ActionRouter(personal)
    mother     = MotherAgent(
        memory, personal, agents,
        classifier, confidence, router,
        model_registry=models,
        connector=connector,
    )

    # ── Teacher loop ───────────────────────────────────────
    teacher = TeacherLoop(memory, personal)
    teacher.start_background()

    # ── Morning brief ──────────────────────────────────────
    brief_gen = MorningBrief(
        memory, personal,
        gmail=gmail, calendar=calendar,
        world_agent=world_agent, life_agent=life_agent,
    )

    # ── Voice ──────────────────────────────────────────────
    listener = VoiceListener()
    speaker  = Speaker()

    # Boot greeting
    name  = personal.get_name()
    hour  = __import__("datetime").datetime.now().hour
    greet = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
    await speaker.say(f"{greet} {name}. Jarvis online.")

    ms  = models.stats()
    await speaker.say(
        f"Running {ms['current_small']} for quick tasks, "
        f"{ms['current_large']} for complex ones."
    )

    # Morning brief on first boot
    if hour < 10:
        brief = await brief_gen.generate()
        await speaker.say(brief)

    # World alerts
    alerts = await world_agent.check_and_alert()
    if alerts:
        await speaker.say("Worth your attention: " + alerts[0])

    print("\n[jarvis] Ready. Commands:\n"
          "  Hey Jarvis <anything>   — main interface\n"
          "  'use GPT-4'             — switch models\n"
          "  'connect Notion'        — connect a service\n"
          "  'connected services'    — list what's connected\n"
          "  'brief'                 — morning digest\n"
          "  'status'                — system stats\n"
          "  'audit'                 — last teacher loop entries\n"
          "  'mute' / 'unmute'       — toggle voice\n"
          "  'quit'                  — shutdown\n")

    # ── Main loop ──────────────────────────────────────────
    async for utterance in listener.stream():
        if not utterance.strip():
            continue

        u = utterance.lower().strip()

        # Built-in commands
        if u in ("status", "jarvis status", "system status"):
            mem_stats   = memory.stats()
            model_stats = models.stats()
            connected   = connector.list_connected()
            msg = (
                f"Memory: {mem_stats['warm']} stored, {mem_stats['people']} people, "
                f"{mem_stats['learnings']} learnings.\n"
                f"Models: {model_stats['current_small']} (fast) / {model_stats['current_large']} (complex). "
                f"Ollama: {'online' if model_stats['ollama_up'] else 'offline'}.\n"
                f"Connected: {', '.join(connected) if connected else 'none'}.\n"
                f"Last response: {mother.latency_ms()}ms."
            )
            await speaker.say(msg)
            continue

        if u in ("brief", "morning brief", "daily brief"):
            await speaker.say(await brief_gen.generate())
            continue

        if u in ("mute", "quiet", "silence"):
            speaker.mute(); print("Jarvis: Muted.")
            continue

        if u in ("unmute", "voice on", "speak"):
            speaker.unmute(); await speaker.say("Voice back on.")
            continue

        if u in ("audit", "show audit"):
            print(teacher.show_audit(n=5))
            continue

        if u in ("connected services", "what's connected", "list connectors"):
            await speaker.say(connector.status_report())
            continue

        if u in ("model stats", "model status"):
            s = models.stats()
            await speaker.say(
                f"Small: {s['current_small']}, Large: {s['current_large']}. "
                f"Ollama: {'up' if s['ollama_up'] else 'down'}."
            )
            continue

        if u in ("quit", "exit", "shutdown", "goodbye jarvis"):
            await speaker.say(f"Goodbye {name}. Everything is saved.")
            break

        # Main routing
        response = await mother.handle(utterance)

        # Flag low-confidence for teacher
        intent = classifier.classify(utterance)
        if intent.confidence < 0.70:
            teacher.flag(utterance, response, intent.confidence)

        await speaker.say(response)


if __name__ == "__main__":
    asyncio.run(boot())
