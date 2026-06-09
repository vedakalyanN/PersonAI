# Jarvis — App Store Deployment Guide

## What This Is

Jarvis is a **PWA wrapped in Capacitor** — the same web app shell talks to the Python backend running locally or on your server.

---

## Architecture

```
iPhone/Android App (Capacitor)
        ↓ HTTP to
  Jarvis API (FastAPI — Python)
        ↓
  Jarvis Core (agentmem + loopforge + all agents)
        ↓
  ~/.jarvis/ (local encrypted storage)
```

---

## Step 1 — Run the backend

```bash
cd jarvis/
pip install -r requirements.txt
export ANTHROPIC_API_KEY=your_key
python api.py
# Running at http://localhost:8000
```

For production, deploy the API to a server:
- Railway, Render, or Fly.io (cheapest)
- Update `const API = 'https://your-server.com'` in index.html

---

## Step 2 — Set up Capacitor

```bash
cd jarvis_app/
npm install

# Add platforms
npx cap add ios
npx cap add android

# Sync
npx cap sync
```

---

## Step 3 — iOS (App Store)

Requirements:
- Mac with Xcode 14+
- Apple Developer account ($99/year)

```bash
npm run ios
# Opens Xcode automatically

# In Xcode:
# 1. Set your Team (Apple Developer account)
# 2. Set Bundle ID: ai.jarvis.personal
# 3. Product → Archive
# 4. Upload to App Store Connect
```

App Store metadata:
- **Name**: Jarvis — Personal AI
- **Category**: Productivity
- **Description**: Your personal AI OS that remembers everything, learns while you sleep, and gets smarter every day.
- **Privacy**: All data stored locally on device. No data sold. No ads.

---

## Step 4 — Android (Play Store)

Requirements:
- Android Studio
- Google Play Developer account ($25 one-time)

```bash
npm run android
# Opens Android Studio automatically

# In Android Studio:
# Build → Generate Signed Bundle/APK
# Upload to Play Console
```

---

## Step 5 — Update API endpoint

For App Store release, the API needs to be on a server (not localhost).

In `index.html`, change:
```javascript
const API = 'http://localhost:8000';
// to:
const API = 'https://your-jarvis-server.com';
```

Recommended hosting:
- **Railway**: $5/month, one-click Python deploy
- **Fly.io**: free tier available
- **Render**: free tier with sleep (use paid for always-on)

---

## App Store Checklist

```
□ API deployed to production server
□ HTTPS enabled (required for App Store)
□ Privacy policy page created
□ App icons (1024x1024 for iOS, 512x512 for Android)
□ Screenshots (6.5" iPhone, iPad if universal)
□ Bundle ID registered: ai.jarvis.personal
□ Push notifications configured (optional)
□ Microphone usage description added to Info.plist
```

---

## Privacy Policy Points (required)

- All conversation data stored locally on device
- No data sold to third parties
- No advertising
- API calls go to Anthropic (Claude) for AI responses
- User can delete all data at any time
- No account required

---

## Monetization Options

| Model | Price | Notes |
|-------|-------|-------|
| Free + API key | $0 | User brings own Anthropic key |
| Subscription | $9.99/month | You cover API costs |
| One-time | $29.99 | Premium forever |
| Freemium | Free + $4.99/mo premium | Best for growth |

Recommended: **Free with own API key** first. Build users. Then add hosted tier.
