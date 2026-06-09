"""
Jarvis API Server — FastAPI bridge between app and core engine.

Endpoints:
  POST /chat          — main conversation
  POST /voice         — audio upload → transcribe → respond
  GET  /status        — system health
  GET  /memory/stats  — memory statistics
  GET  /brief         — morning brief
  GET  /connectors    — list connected services
  POST /connect       — start connect flow
  POST /model/switch  — switch active model
  WS   /stream        — streaming responses (future)
"""

import asyncio
import sys
import os

# Add jarvis core to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import uvicorn

from agents.mother.orchestrator  import MotherAgent
from agents.personal.agent       import PersonalAgent
from agents.world.agent          import WorldAgent
from agents.relationship.agent   import RelationshipAgent
from agents.life.agent           import LifeAgent
from agents.communication.agent  import CommunicationAgent
from agents.futures.agent        import FuturesAgent
from agents.browser.agent        import BrowserAgent
from agents.clone.agent          import CloneAgent, DecisionLogger, VoiceModel
from memory.store                import MemoryStore
from core.classifier             import IntentClassifier
from core.confidence             import ConfidenceGate
from core.router                 import ActionRouter
from core.models                 import ModelRegistry
from core.emotion                import EmotionalSpikeDetector
from scheduler.teacher           import TeacherLoop
from tools.connector             import UniversalConnector, ConnectorConversation
from tools.morning_brief         import MorningBrief


app = FastAPI(title="Jarvis API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global state — initialized on startup
state = {}


@app.on_event("startup")
async def startup():
    memory   = MemoryStore()
    personal = PersonalAgent(memory)
    models   = ModelRegistry()
    await models.boot_check()

    connector   = UniversalConnector()
    world_agent = WorldAgent(memory, personal)
    life_agent  = LifeAgent(memory, personal)

    decision_logger = DecisionLogger()
    voice_model     = VoiceModel()
    clone_agent     = CloneAgent(memory, personal, decision_logger, voice_model)

    agents = {
        "world":         world_agent,
        "relationship":  RelationshipAgent(memory, personal),
        "life":          life_agent,
        "communication": CommunicationAgent(memory, personal),
        "futures":       FuturesAgent(memory, personal),
        "browser":       BrowserAgent(memory, personal),
    }

    mother = MotherAgent(
        memory, personal, agents,
        IntentClassifier(personal), ConfidenceGate(), ActionRouter(personal),
        model_registry=models,
        connector=connector,
        clone_agent=clone_agent,
    )

    teacher = TeacherLoop(memory, personal)
    teacher.start_background()

    state.update({
        "memory": memory, "personal": personal,
        "mother": mother, "models": models,
        "connector": connector, "teacher": teacher,
        "world": world_agent, "life": life_agent,
        "emotion": EmotionalSpikeDetector(),
        "brief": MorningBrief(memory, personal, world_agent=world_agent, life_agent=life_agent),
        "clone": clone_agent,
    })

    print(f"[api] Jarvis API ready. User: {personal.get_name()}")


# ── Request / Response models ─────────────────────────────────────────────────

class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = "default"

class ChatResponse(BaseModel):
    response:   str
    latency_ms: float
    tier:       str
    emotion:    dict

class ModelSwitchRequest(BaseModel):
    model: str

class ConnectRequest(BaseModel):
    service:     str
    credentials: Optional[dict] = None


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    mother  = state["mother"]
    emotion = state["emotion"]
    clf     = IntentClassifier(state["personal"])

    emotional_state = emotion.detect(req.message)
    response        = await mother.handle(req.message)
    intent          = clf.classify(req.message)

    # Flag low-confidence for teacher
    if intent.confidence < 0.70:
        state["teacher"].flag(req.message, response, intent.confidence)

    return ChatResponse(
        response   = response,
        latency_ms = mother.latency_ms(),
        tier       = intent.tier.name,
        emotion    = {
            "label":        emotional_state.label,
            "arousal":      emotional_state.arousal,
            "memory_boost": emotional_state.memory_boost,
        },
    )


@app.post("/voice")
async def voice_chat(audio: UploadFile = File(...)):
    """Audio file → transcribe → chat."""
    try:
        import whisper
        import tempfile
        import shutil

        # Save uploaded audio
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            shutil.copyfileobj(audio.file, tmp)
            tmp_path = tmp.name

        # Transcribe
        model    = whisper.load_model("tiny")
        result   = model.transcribe(tmp_path)
        text     = result["text"].strip()

        # Route through chat
        req      = ChatRequest(message=text)
        response = await chat(req)
        return {"transcribed": text, **response.dict()}

    except ImportError:
        raise HTTPException(503, "Whisper not installed. Run: pip install openai-whisper")
    except Exception as e:
        raise HTTPException(500, str(e))


@app.get("/status")
async def status():
    mem_stats   = state["memory"].stats()
    model_stats = state["models"].stats()
    connected   = state["connector"].list_connected()
    clone_stats = state["clone"].decisions.stats()

    return {
        "user":      state["personal"].get_name(),
        "memory":    mem_stats,
        "models":    model_stats,
        "connected": connected,
        "clone":     {
            **clone_stats,
            "ready":   state["clone"].is_ready(),
            "message": state["clone"].readiness_message(),
        },
        "latency_ms": state["mother"].latency_ms(),
    }


@app.get("/brief")
async def morning_brief():
    brief = await state["brief"].generate()
    return {"brief": brief}


@app.get("/memory/stats")
async def memory_stats():
    return state["memory"].stats()


@app.get("/memory/search")
async def memory_search(q: str, limit: int = 5):
    results = state["memory"].recall_moe(q, limit=limit)
    return {
        "query":   q,
        "results": [
            {"content": m.content, "expert": m.expert.value,
             "retention": round(m.retention_score, 2)}
            for m in results
        ],
    }


@app.get("/connectors")
async def list_connectors():
    connected = state["connector"].list_connected()
    return {"connected": connected, "count": len(connected)}


@app.post("/connect")
async def connect_service(req: ConnectRequest):
    conn = state["connector"]

    if req.credentials:
        # Credentials provided directly (from app UI)
        result = conn.store(req.service, req.credentials)
        return {"status": "connected", "message": result}
    else:
        # Start conversation flow
        from tools.connector import ConnectorConversation
        conv   = ConnectorConversation(conn)
        prompt = await conv.start(req.service)
        return {"status": "needs_credentials", "prompt": prompt, "service": req.service}


@app.delete("/connect/{service}")
async def disconnect_service(service: str):
    result = state["connector"].disconnect(service)
    return {"status": "disconnected", "message": result}


@app.post("/model/switch")
async def switch_model(req: ModelSwitchRequest):
    result = state["models"].switch(req.model)
    return {"result": result, "stats": state["models"].stats()}


@app.get("/models")
async def list_models():
    from core.models import MODELS, ALIASES
    return {
        "models":  {k: {"provider": v.provider.value, "cost": v.cost_per_1k_tokens}
                    for k, v in MODELS.items()},
        "aliases": list(ALIASES.keys()),
        "current": state["models"].stats(),
    }


@app.get("/world/alerts")
async def world_alerts():
    alerts = await state["world"].check_and_alert()
    return {"alerts": alerts}


@app.get("/people/{name}")
async def get_person(name: str):
    person = state["memory"].recall_person(name)
    if not person:
        return {"found": False, "name": name}
    memories = state["memory"].recall(name, limit=3)
    return {
        "found":    True,
        "profile":  person,
        "memories": [{"content": m.content, "expert": m.expert.value} for m in memories],
    }


@app.get("/clone/status")
async def clone_status():
    clone = state["clone"]
    return {
        "ready":   clone.is_ready(),
        "message": clone.readiness_message(),
        "stats":   clone.decisions.stats(),
    }


@app.get("/audit")
async def audit_log():
    return {"log": state["teacher"].show_audit(n=20)}


@app.get("/health-profile")
async def get_health_profile():
    from core.consequence import HealthProfile
    hp = HealthProfile()
    return {"profile": hp.profile, "summary": hp.summary()}

@app.post("/health-profile")
async def add_health_item(item: str, severity: float = 0.7,
                           message: str = "", action: str = ""):
    from core.consequence import HealthProfile
    hp = HealthProfile()
    result = hp.add(item, severity, message, action)
    return {"result": result, "profile": hp.profile}

@app.delete("/health-profile/{item}")
async def remove_health_item(item: str):
    from core.consequence import HealthProfile
    hp = HealthProfile()
    result = hp.remove(item)
    return {"result": result}

@app.get("/preferences")
async def get_preferences():
    from core.consequence import PreferenceGraph
    pg = PreferenceGraph(state["memory"])
    return {"preferences": pg._prefs}

@app.post("/preferences")
async def add_preference(item: str, sentiment: str,
                          strength: float = 0.7, domain: str = "general"):
    from core.consequence import PreferenceGraph
    pg = PreferenceGraph(state["memory"])
    pg.record(item, sentiment, strength, domain)
    return {"recorded": True, "item": item, "sentiment": sentiment}


if __name__ == "__main__":
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=False)
