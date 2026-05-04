# AI Support Agent — Multi-Agent Ticket Router

A production-grade multi-agent system that automatically triages incoming customer support emails, routes them to the right specialist, and drafts a reply — ready for human review and sending.

Built with the **Anthropic Claude API** and **FastAPI**. Designed for a WordPress theme business selling on Envato marketplace, but the architecture is generic enough to adapt to any support inbox.

---

## Demo

![Pipeline flow](https://placehold.co/800x400?text=Triage+%E2%86%92+Router+%E2%86%92+Specialist+%E2%86%92+Gmail+Draft)

> Select an email → click **Run pipeline** → watch the 4-agent chain execute in real time → review the drafted reply.

---

## How It Works

```
Incoming Email (Gmail)
        │
        ▼
┌───────────────────────────────────────────┐
│              FastAPI Backend              │
│                                           │
│  1. Triage Agent                          │
│     Classifies the email:                 │
│     category · urgency · confidence score │
│     escalation flag                       │
│                                           │
│  2. Router                                │
│     Reads structured triage output.       │
│     Routes to specialist or escalates     │
│     to human review if confidence < 0.70  │
│                                           │
│  3. Specialist Agent                      │
│     One of five focused agents:           │
│     technical · license · billing         │
│     feature · general                     │
│     Each has a tight, role-specific       │
│     system prompt                         │
│                                           │
│  4. Gmail Draft                           │
│     Saves the reply as a Gmail draft,     │
│     threaded to the original email.       │
│     Human reviews → sends.                │
└───────────────────────────────────────────┘
        │
        ▼
 Gmail Draft (you review and send)
```

---

## Why Multi-Agent?

A single agent handling all ticket types would need a bloated system prompt trying to be simultaneously expert in PHP debugging, Envato licensing law, billing procedures, and product feedback. Context pollution degrades quality across the board.

Splitting into specialist agents keeps each one's context tight and focused. You can improve the `technical` specialist without touching `billing`. You can swap one model for another per role. Each agent is independently testable.

---

## Confidence Thresholding

The triage agent returns a `confidence` score between 0 and 1. Anything below **0.70** is automatically escalated to human review instead of being auto-drafted. This is the key guard against misclassification cascades — where a billing issue gets routed to technical support and receives a confident but entirely wrong debugging guide.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Agent framework | [Anthropic Claude API](https://docs.anthropic.com) (`claude-sonnet-4-20250514`) |
| Backend | [FastAPI](https://fastapi.tiangolo.com) + [Uvicorn](https://www.uvicorn.org) |
| Email integration | [Gmail API](https://developers.google.com/gmail/api) + Google Pub/Sub |
| Frontend | Vanilla HTML/CSS/JS (served by FastAPI) |
| Language | Python 3.11+ |

---

## Project Structure

```
ai-support-agent/
├── index.html              ← Frontend demo UI
├── .env.example            ← Environment variable template
├── .gitignore
├── README.md
└── backend/
    ├── main.py             ← FastAPI app — routes + serves frontend
    ├── pipeline.py         ← Orchestrates the 4-step agent chain
    ├── agents.py           ← Claude API calls + all system prompts
    ├── router.py           ← Confidence thresholding + routing logic
    ├── gmail.py            ← Gmail API: fetch email, save draft, Pub/Sub
    └── requirements.txt    ← Python dependencies
```

---

## Local Setup

### 1. Clone the repo

```bash
git clone https://github.com/YOUR_USERNAME/ai-support-agent.git
cd ai-support-agent
```

### 2. Create and activate a virtual environment

```bash
# Mac / Linux
python -m venv .venv
source .venv/bin/activate

# Windows PowerShell
python -m venv .venv
.venv\Scripts\Activate.ps1

# If you get a scripts-disabled error on Windows, run this first:
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### 3. Install dependencies

```bash
pip install -r backend/requirements.txt
```

### 4. Configure environment

```bash
cp .env.example .env
```

Open `.env` and add your Anthropic API key:

```
ANTHROPIC_API_KEY=sk-ant-...
```

Get your key at [console.anthropic.com](https://console.anthropic.com).

### 5. Export the key to your terminal session

```bash
# Mac / Linux
export ANTHROPIC_API_KEY=sk-ant-...

# Windows PowerShell
$env:ANTHROPIC_API_KEY = "sk-ant-..."
```

### 6. Start the server

```bash
cd backend
uvicorn main:app --reload --port 8000
```

### 7. Open the demo

Visit **http://localhost:8000** in your browser. You'll see a simulated inbox with four sample support tickets. Click any email and hit **Run pipeline** to watch the agents work.

---

## API Reference

### `POST /pipeline`

Run the full agent pipeline on a support email.

**Request:**
```json
{
  "from_name":  "Marco Rossi",
  "from_email": "marco.r@gmail.com",
  "subject":    "Fatal error after theme activation",
  "body":       "I activated Kalium and get a fatal PHP error on line 47..."
}
```

**Response:**
```json
{
  "triage": {
    "category":       "technical",
    "urgency":        "high",
    "confidence":     0.95,
    "summary":        "Fatal PHP error on theme activation with WordPress 6.5",
    "escalate":       false,
    "escalate_reason": null
  },
  "routing": {
    "specialist": "technical",
    "escalate":   false,
    "reason":     null,
    "log":        ["Routing to specialist: technical"]
  },
  "draft":       "Hi Marco,\n\nThank you for reaching out...",
  "audit_log":   ["[+0ms] Pipeline started", "[+1ms] Triage agent started", "..."],
  "duration_ms": 2841,
  "escalated":   false
}
```

### `GET /health`

```json
{ "status": "ok", "model": "claude-sonnet-4-20250514" }
```

---

## Gmail Integration (Production)

To connect a real Gmail inbox:

**1. Set up Google Cloud credentials**

- Go to [console.cloud.google.com](https://console.cloud.google.com)
- Create a project → enable the Gmail API
- Create OAuth2 credentials (Desktop App) → download `credentials.json`
- Place `credentials.json` in the `backend/` folder

**2. Authenticate**

```bash
python backend/gmail.py --setup
```

This opens a browser login and saves `token.json` locally. Run once.

**3. Subscribe your inbox to Pub/Sub**

```bash
export PUBSUB_TOPIC=projects/your-project/topics/gmail-support-push
python backend/gmail.py --watch
```

**4. Add a webhook endpoint**

Add `POST /gmail/webhook` to `main.py`. On each new email, call:

```python
from gmail import fetch_email, save_draft, get_new_message_ids

# Parse Pub/Sub notification → get message IDs → fetch → run pipeline → save draft
message_ids = get_new_message_ids(history_id)
for mid in message_ids:
    email = fetch_email(mid)
    result = run_pipeline(email, client, MODEL)
    if not result.escalated:
        save_draft(email, result.draft)
```

The `gmail.py` module handles OAuth2 token refresh automatically.

---

## Specialist Agents

| Category | Triggered when | System prompt focus |
|---|---|---|
| `technical` | PHP errors, theme bugs, install issues | Troubleshooting steps, WordPress/PHP expertise |
| `license` | Envato license questions, multi-site usage | Regular vs Extended License rules |
| `billing` | Duplicate charges, refund requests | Envato Resolution Centre guidance |
| `feature` | New functionality requests | Acknowledge, log, set expectations |
| `general` | Anything else | Clear, friendly reply |

---

## Escalation Rules

A ticket is escalated to human review (no draft generated) when any of these conditions are met:

- Triage confidence is below **0.70**
- Category is `billing` AND urgency is `high`
- Triage agent explicitly flags the ticket (abusive language, legal dispute, chargeback)

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | **Required.** Your Anthropic API key |
| `MODEL` | `claude-sonnet-4-20250514` | Claude model to use |
| `CONFIDENCE_THRESHOLD` | `0.70` | Below this score → escalate to human |
| `PUBSUB_TOPIC` | — | GCP Pub/Sub topic for Gmail push notifications |

---

## License

MIT
