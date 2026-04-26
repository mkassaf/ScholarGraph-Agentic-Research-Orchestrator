# ScholarAgent — Installation & Deployment Guide

---

## Prerequisites

- Python 3.11+
- A [Google AI Studio](https://aistudio.google.com) account (for Gemini API key)
- A [Firecrawl](https://firecrawl.dev) account (for web scraping)
- A [Microsoft Azure](https://portal.azure.com) account (for Teams bot)

---

## 1. Local Setup

### 1.1 Clone & install dependencies

```bash
git clone https://github.com/your-username/ScholarGraph-Agentic-Research-Orchestrator.git
cd ScholarGraph-Agentic-Research-Orchestrator

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

### 1.2 Configure environment variables

```bash
cp .env.example .env
```

Open `.env` and fill in every value:

```env
# Google Gemini
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash-lite

# Firecrawl
FIRECRAWL_API_KEY=your_firecrawl_api_key

# Microsoft Teams Bot
MICROSOFT_APP_ID=your_azure_app_id
MICROSOFT_APP_PASSWORD=your_azure_app_password

# Optional: cap papers per run (default 15)
MAX_PAPERS=15
```

#### Where to get each key

| Key | Where to find it |
|-----|-----------------|
| `GEMINI_API_KEY` | [aistudio.google.com](https://aistudio.google.com) → **Get API key** |
| `FIRECRAWL_API_KEY` | [firecrawl.dev](https://firecrawl.dev) → Dashboard → API Keys |
| `MICROSOFT_APP_ID` | Azure Portal → App Registrations → your app → **Application (client) ID** |
| `MICROSOFT_APP_PASSWORD` | Azure Portal → App Registrations → your app → Certificates & secrets → **Client secret Value** |

### 1.3 Run the server

```bash
uvicorn src.api.main:app --reload --port 8000
```

The server exposes:

| Endpoint | Purpose |
|----------|---------|
| `GET  /health` | Liveness check |
| `POST /api/messages` | Teams Bot Framework webhook |
| `POST /api/run` | Direct test trigger (no Teams needed) |

### 1.4 Test without Teams

```bash
curl -X POST http://localhost:8000/api/run \
  -H "Content-Type: application/json" \
  -d '{"url": "https://conf.researchr.org/track/icse-2026/icse-2026-research-track"}'
```

You will get back the Adaptive Card JSON and a list of papers found.

---

## 2. Register the Microsoft Teams Bot

### Step 1 — Register an Azure App

1. Go to [portal.azure.com](https://portal.azure.com)
2. Search for **"App registrations"** → click **"+ New registration"**
3. Fill in:
   - **Name:** `ScholarAgent`
   - **Supported account types:** *Accounts in any organizational directory and personal Microsoft accounts*
4. Click **"Register"**
5. On the Overview page, copy the **Application (client) ID** → this is your `MICROSOFT_APP_ID`

### Step 2 — Create a Client Secret

1. In the left sidebar → **Certificates & secrets** → **+ New client secret**
2. Set a description and expiry → click **"Add"**
3. Copy the **Value** immediately (it disappears after you navigate away) → this is your `MICROSOFT_APP_PASSWORD`

### Step 3 — Create an Azure Bot resource

1. Search for **"Azure Bot"** → **"+ Create"**
2. Fill in:
   - **Bot handle:** `ScholarAgent`
   - **Microsoft App ID:** select *Use existing app registration* → paste your App ID
3. Click **"Review + create"** → **"Create"**

### Step 4 — Add the Teams Channel

1. Open your Azure Bot resource → **Channels** in the left sidebar
2. Click the **Microsoft Teams** icon → accept the terms → **"Apply"**

### Step 5 — Set the Messaging Endpoint

1. In your Azure Bot resource → **Configuration**
2. Set **Messaging endpoint** to your server URL:
   ```
   https://your-deployed-app.com/api/messages
   ```
3. Click **"Apply"**

> For local testing, use ngrok (see section 3 below) before deploying.

---

## 3. Local Testing with ngrok (Teams → localhost)

ngrok creates a public HTTPS tunnel to your local server so Teams can reach it.

```bash
# Install ngrok: https://ngrok.com/download
ngrok http 8000
```

ngrok will print something like:
```
Forwarding  https://abc123.ngrok-free.app -> http://localhost:8000
```

Copy the `https://...ngrok-free.app` URL and paste it into Azure Bot → Configuration:
```
https://abc123.ngrok-free.app/api/messages
```

Then start your local server and test via Teams directly.

> Note: Free ngrok URLs change every restart. Update the Azure Bot endpoint each time or use a paid ngrok plan with a fixed domain.

---

## 4. Deploy to Render (Recommended for Hobby Tier)

### 4.1 Push your code to GitHub

```bash
git add .
git commit -m "initial ScholarAgent implementation"
git push origin main
```

### 4.2 Create a new Web Service on Render

1. Go to [render.com](https://render.com) → **"New +"** → **"Web Service"**
2. Connect your GitHub repository
3. Fill in:
   - **Name:** `scholar-agent`
   - **Region:** closest to you
   - **Branch:** `main`
   - **Runtime:** `Python 3`
   - **Build command:**
     ```bash
     pip install -r requirements.txt
     ```
   - **Start command:**
     ```bash
     uvicorn src.api.main:app --host 0.0.0.0 --port $PORT
     ```
4. Under **"Advanced"** → **"Add Environment Variables"** — add all keys from your `.env`
5. Click **"Create Web Service"**

Render gives you a URL like `https://scholar-agent.onrender.com`.

### 4.3 Update Azure Bot endpoint

Go back to Azure Bot → Configuration → set:
```
https://scholar-agent.onrender.com/api/messages
```

> **Free tier note:** Render free services spin down after 15 minutes of inactivity. The first request after a cold start can take ~30 seconds. Upgrade to the Starter plan ($7/mo) to avoid this.

---

## 5. Deploy to Railway (Alternative)

### 5.1 Install the Railway CLI

```bash
npm install -g @railway/cli
railway login
```

### 5.2 Create and deploy the project

```bash
cd ScholarGraph-Agentic-Research-Orchestrator
railway init          # creates a new Railway project
railway up            # deploys from current directory
```

### 5.3 Set environment variables

```bash
railway variables set GEMINI_API_KEY=your_key
railway variables set FIRECRAWL_API_KEY=your_key
railway variables set MICROSOFT_APP_ID=your_id
railway variables set MICROSOFT_APP_PASSWORD=your_password
railway variables set MAX_PAPERS=15
```

Or go to your Railway project dashboard → **Variables** tab and paste them there.

### 5.4 Set the start command

In Railway dashboard → **Settings** → **Deploy** → **Start command:**
```bash
uvicorn src.api.main:app --host 0.0.0.0 --port $PORT
```

Railway gives you a URL like `https://scholar-agent.up.railway.app`.
Update the Azure Bot messaging endpoint to:
```
https://scholar-agent.up.railway.app/api/messages
```

---

## 6. Add the Bot to a Teams Channel

1. In Teams, click **"Apps"** in the left sidebar → **"Manage your apps"**
2. Click **"Upload an app"** → **"Upload a custom app"**
3. Create a minimal `manifest.json` (see below) and zip it with two icon files
4. Upload the zip

### Minimal manifest.json

```json
{
  "$schema": "https://developer.microsoft.com/en-us/json-schemas/teams/v1.16/MicrosoftTeams.schema.json",
  "manifestVersion": "1.16",
  "version": "1.0.0",
  "id": "YOUR_MICROSOFT_APP_ID",
  "packageName": "com.scholaragent",
  "developer": {
    "name": "Your Name",
    "websiteUrl": "https://your-deployed-app.com",
    "privacyUrl": "https://your-deployed-app.com",
    "termsOfUseUrl": "https://your-deployed-app.com"
  },
  "name": { "short": "ScholarAgent", "full": "ScholarAgent Research Bot" },
  "description": {
    "short": "Summarizes research papers into Teams briefings.",
    "full": "Provide a conference URL and ScholarAgent extracts and synthesizes all papers into a structured Technical Brief."
  },
  "icons": { "color": "color.png", "outline": "outline.png" },
  "accentColor": "#0078D4",
  "bots": [
    {
      "botId": "YOUR_MICROSOFT_APP_ID",
      "scopes": ["personal", "team", "groupchat"],
      "isNotificationOnly": false
    }
  ],
  "permissions": ["identity", "messageTeamMembers"],
  "validDomains": ["your-deployed-app.com"]
}
```

Replace `YOUR_MICROSOFT_APP_ID` with your actual App ID and `your-deployed-app.com` with your Render/Railway URL.

> The two icon files (`color.png` 192×192, `outline.png` 32×32) are required by Teams. Any placeholder PNGs will work for development.

---

## 7. Usage

Once the bot is installed in a Teams channel, send it a message with a conference or paper listing URL:

```
https://conf.researchr.org/track/icse-2026/greens-2026
```

The bot replies with:
```
🔍 Analyzing papers… I'll post the brief here when it's ready.
```

Then posts the full Adaptive Card brief with per-paper summaries and "Open Paper" buttons when the pipeline completes (~30–90 seconds depending on paper count).

---

## 8. Troubleshooting

| Symptom | Fix |
|---------|-----|
| `401 Unauthorized` from Teams | Check `MICROSOFT_APP_ID` and `MICROSOFT_APP_PASSWORD` are correct and the Azure Bot messaging endpoint URL is saved |
| `No links found` | The conference page may require JavaScript rendering. Try a direct paper list URL or a page Firecrawl can map statically |
| Card not posting after analysis | Check server logs for `Proactive send failed` — the conversation reference may be stale (re-send a message to the bot to refresh it) |
| Render cold start timeout | Upgrade to Render Starter or use Railway, which doesn't spin down |
| `pdfplumber` extraction empty | Some PDFs are image-scanned. Future enhancement: add OCR via `pytesseract` |
