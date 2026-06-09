# Jarvis — Personal AI OS

Built on **agentmem** (runtime memory) + **loopforge** (self-improvement audit trail).

---

## What It Is

Not a chatbot. A personal operating system that:
- Knows you before you ask anything (identity vector)
- Remembers like a human brain (MoE tiered memory)
- Gets smarter every night without retraining (teacher loop)
- Costs almost nothing to run (Tier 0-3 cost gate)
- Works across voice, text, browser, desktop

---

## Architecture

```
JARVIS (Mother Agent)
  ├── Personal Agent      — identity vector, injected everywhere
  ├── Memory Agent        — MoE brain-like tiered memory (agentmem)
  ├── World Agent         — news filtered to you
  ├── Relationship Agent  — people graph, person weighting
  ├── Life Agent          — calendar intelligence, nudges
  ├── Communication Agent — drafts in your voice
  ├── Browser Agent       — controls any website/app
  └── Futures Agent       — first-principles creative thinking

TEACHER LOOP (loopforge mechanic)
  — Runs nightly at 2am
  — Reviews flagged low-confidence interactions
  — Scores via LLM-as-judge
  — Writes learnings back to agentmem store
  — Commits to audit log
```

---

## How agentmem Powers This

agentmem's core mechanic:
> Pull what worked → inject into prompt → run → score → write back if improved

Jarvis extends this:
- Memory is tiered (hot/warm/cold) not flat JSON
- Learnings are MoE-routed per expert domain
- Person-weighted retention (Ashish vs astrophysicist)
- Emotional spike detection adjusts retention scores
- Top learnings injected into every LLM call automatically

---

## How loopforge Powers This

loopforge's core mechanic:
> Propose change → locked eval → keep if improved → git commit → repeat

Jarvis applies this nightly:
- Teacher reviews flagged interactions (locked eval = LLM-as-judge)
- Generates better responses
- Ratchet: only writes if score >= 0.65 (same threshold as agentmem)
- Audit log = loopforge's git log equivalent (append-only JSONL)

---

## Quick Start

```bash
git clone <this-repo>
cd jarvis
pip install -r requirements.txt
export ANTHROPIC_API_KEY=your_key
python main.py
```

First run → 10min onboarding interview → profile saved → Jarvis knows you.

---

## Cost

| Layer         | Cost/day |
|---------------|----------|
| Tier 0-1      | $0       |
| Tier 2 (Phi3) | ~$0.02   |
| Tier 3 (Claude)| ~$0.20  |
| Teacher loop  | ~$0.05/night |
| **Total**     | **~$0.30/day** |

---

## Phase Roadmap

- **Phase 1** (now): Core loop, memory, personal agent, teacher loop, text interface
- **Phase 2**: Voice (Whisper + Kokoro + Porcupine wake word)
- **Phase 3**: Browser agent (Vercel agent-browser), Gmail/Calendar tools
- **Phase 4**: Mobile companion, world awareness live, relationship nudges
- **Phase 5**: Clone layer, LoRA personalization, OS-level integration

---

## Repos

- agentmem: https://github.com/vedakalyanN/agentmem
- loopforge: https://github.com/vedakalyanN/loopforge
