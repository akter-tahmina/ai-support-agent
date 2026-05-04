"""
pipeline.py
Orchestrates the full multi-agent support ticket pipeline:
  Triage Agent → Router → Specialist Agent → (Gmail Draft)
"""

import time
import logging
from dataclasses import dataclass, field

import anthropic

from agents import run_triage_agent, run_specialist_agent
from router import route, RoutingResult

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    triage: dict
    routing: RoutingResult
    draft: str | None
    audit_log: list[str]
    duration_ms: int
    escalated: bool


def run_pipeline(
    email: dict,
    client: anthropic.Anthropic,
    model: str,
    confidence_threshold: float = 0.70,
) -> PipelineResult:
    """
    Run the full multi-agent pipeline for a single support email.

    Args:
        email: dict with keys from_name, from_email, subject, body,
               and optionally thread_id, message_id
        client: Anthropic API client
        model:  Claude model string
        confidence_threshold: below this, route to human escalation

    Returns:
        PipelineResult with triage output, routing decision, draft text,
        full audit log, and total duration.
    """
    audit_log: list[str] = []
    t0 = time.monotonic()

    def ms() -> int:
        return int((time.monotonic() - t0) * 1000)

    def log(msg: str) -> None:
        entry = f"[+{ms()}ms] {msg}"
        audit_log.append(entry)
        logger.info(entry)

    log(f"Pipeline started — subject: \"{email['subject']}\" from {email['from_email']}")

    # ── Step 1: Triage Agent ──────────────────────────────────────────────────
    log("Triage agent started")
    triage = run_triage_agent(email, client, model)
    log(
        f"Triage complete — category={triage['category']} "
        f"urgency={triage['urgency']} "
        f"confidence={round(triage['confidence'] * 100)}%"
    )
    if triage.get("escalate"):
        log(f"Escalation flagged by triage: {triage.get('escalate_reason')}")

    # ── Step 2: Router ────────────────────────────────────────────────────────
    log("Router evaluating triage output")
    routing = route(triage, confidence_threshold)
    for entry in routing.log:
        log(entry)

    if routing.escalate:
        log(f"Escalation triggered: {routing.reason}")
        log(f"Pipeline ended (escalated) in {ms()}ms")
        return PipelineResult(
            triage=triage,
            routing=routing,
            draft=None,
            audit_log=audit_log,
            duration_ms=ms(),
            escalated=True,
        )

    log(f"Router dispatched to: {routing.specialist}")

    # ── Step 3: Specialist Agent ──────────────────────────────────────────────
    log(f"Specialist agent ({routing.specialist}) started")
    draft = run_specialist_agent(email, routing.specialist, client, model)
    log(f"Draft generated — {len(draft)} characters")

    # ── Step 4: Save Gmail Draft (production) ─────────────────────────────────
    # In production, call gmail.save_draft(email, draft, access_token) here.
    # Omitted for local demo — the draft text is returned to the frontend.
    log("Draft ready (Gmail save skipped in local mode)")

    duration = ms()
    log(f"Pipeline complete in {duration}ms")

    return PipelineResult(
        triage=triage,
        routing=routing,
        draft=draft,
        audit_log=audit_log,
        duration_ms=duration,
        escalated=False,
    )
