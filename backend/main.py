"""
main.py
FastAPI server — exposes the multi-agent pipeline as an HTTP API.
The existing index.html frontend calls these endpoints.

Run:
    uvicorn main:app --reload --port 8000
"""

import os
import logging
from pathlib import Path

import anthropic
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, EmailStr

from pipeline import run_pipeline, PipelineResult

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


# ── Config ────────────────────────────────────────────────────────────────────

API_KEY             = os.getenv("ANTHROPIC_API_KEY", "")
MODEL               = os.getenv("MODEL", "claude-sonnet-4-20250514")
CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "0.70"))

if not API_KEY:
    raise RuntimeError(
        "ANTHROPIC_API_KEY environment variable is not set.\n"
        "Run:  export ANTHROPIC_API_KEY=sk-ant-..."
    )

client = anthropic.Anthropic(api_key=API_KEY)


# ── FastAPI app ───────────────────────────────────────────────────────────────

app = FastAPI(
    title="Support Ticket Router",
    description="Multi-agent support ticket triage and draft generation",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # tighten in production
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request / Response models ─────────────────────────────────────────────────

class EmailPayload(BaseModel):
    from_name:  str
    from_email: str
    subject:    str
    body:       str
    thread_id:  str | None = None
    message_id: str | None = None


class PipelineResponse(BaseModel):
    triage:      dict
    routing:     dict
    draft:       str | None
    audit_log:   list[str]
    duration_ms: int
    escalated:   bool


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL}


@app.post("/pipeline", response_model=PipelineResponse)
def run(payload: EmailPayload):
    """
    Run the full multi-agent pipeline for a support email.
    Returns triage metadata, routing decision, and drafted reply.
    """
    logger.info(f"POST /pipeline — subject: '{payload.subject}' from {payload.from_email}")

    try:
        result: PipelineResult = run_pipeline(
            email=payload.model_dump(),
            client=client,
            model=MODEL,
            confidence_threshold=CONFIDENCE_THRESHOLD,
        )
    except anthropic.APIError as e:
        logger.error(f"Anthropic API error: {e}")
        raise HTTPException(status_code=502, detail=f"Claude API error: {e}")
    except Exception as e:
        logger.exception("Pipeline error")
        raise HTTPException(status_code=500, detail=str(e))

    return PipelineResponse(
        triage=result.triage,
        routing={
            "specialist":  result.routing.specialist,
            "escalate":    result.routing.escalate,
            "reason":      result.routing.reason,
            "log":         result.routing.log,
        },
        draft=result.draft,
        audit_log=result.audit_log,
        duration_ms=result.duration_ms,
        escalated=result.escalated,
    )


# ── Serve frontend ────────────────────────────────────────────────────────────
# Serves index.html from the parent directory.

FRONTEND_DIR = Path(__file__).parent.parent

@app.get("/")
def serve_index():
    return FileResponse(FRONTEND_DIR / "index.html")
