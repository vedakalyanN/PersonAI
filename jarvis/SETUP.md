# Jarvis Setup Guide — Phase 1, 2, 3

## Quick Start (Phase 1 — text only)

```bash
git clone <repo>
cd jarvis
pip install anthropic httpx apscheduler python-dotenv
export ANTHROPIC_API_KEY=your_key
python main.py
```

---

## Phase 2 — Voice

### STT (Whisper — local, free)
```bash
pip install openai-whisper
```

### TTS (choose one)
```bash
# Option A: pyttsx3 (works everywhere, offline)
pip install pyttsx3

# Option B: Kokoro (best quality, neural)
pip install kokoro sounddevice

# Option C: macOS say (Mac only — zero install)
# Already works on Mac. No install needed.
```

### Microphone
```bash
# Mac
brew install portaudio
pip install pyaudio

# Linux
sudo apt install portaudio19-dev
pip install pyaudio
```

### Wake Word (optional — say "Hey Jarvis")
```bash
pip install pvporcupine
# Get free API key: picovoice.ai
export PORCUPINE_API_KEY=your_key
```

---

## Phase 3 — Tools

### Gmail + Calendar

1. Go to console.cloud.google.com
2. Create a project → Enable Gmail API + Calendar API
3. Create OAuth2 credentials (Desktop app)
4. Download credentials JSON
5. Save as: `~/.jarvis/gmail_credentials.json`
6. Run Jarvis — it will open browser for OAuth on first launch

### Browser Automation

```bash
# Playwright (Python)
pip install playwright
playwright install chromium

# Agent Browser (Vercel — AI native)
npm install -g agent-browser
agent-browser install
```

### Credential Vault (for sites without API)
```
Say: "Store my LinkedIn credentials"
Jarvis will prompt for username + password
Stored locally at ~/.jarvis/.vault/ (AES-256, owner-only permissions)
Never sent to cloud
```

---

## Environment Variables

```bash
export ANTHROPIC_API_KEY=your_key          # required
export PORCUPINE_API_KEY=your_key          # optional, wake word
```

---

## File Structure

```
~/.jarvis/
  profile.json              # your identity vector
  memory.db                 # MoE memory store
  audit.jsonl               # loopforge audit log
  gmail_credentials.json    # Google OAuth (you create)
  gmail_token.json          # auto-created after first login
  calendar_token.json       # auto-created after first login
  .vault/
    creds.json              # encrypted credentials (local only)
```

---

## Commands

```
"Hey Jarvis <anything>"     main interface
"brief" / "morning brief"   daily digest
"status"                    memory + system stats
"audit"                     last 5 teacher loop entries
"mute" / "unmute"           toggle voice
"quit" / "exit"             shutdown
```
