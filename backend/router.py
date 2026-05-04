"""
router.py
Routes triage output to the correct specialist.
Handles confidence thresholding and escalation logic.
"""

from dataclasses import dataclass, field

VALID_CATEGORIES = {"technical", "license", "billing", "feature", "general"}


@dataclass
class RoutingResult:
    specialist: str | None       # None if escalated
    escalate: bool
    reason: str | None
    log: list[str] = field(default_factory=list)


def route(triage: dict, confidence_threshold: float = 0.70) -> RoutingResult:
    """
    Determine which specialist to dispatch to based on triage output.

    Returns a RoutingResult. If escalate=True, specialist is None and
    the ticket should go to a human review queue.
    """
    log: list[str] = []

    # Hard escalation flag from triage agent
    if triage.get("escalate"):
        reason = triage.get("escalate_reason") or "Triage agent flagged escalation"
        log.append(f"Triage flagged escalation: {reason}")
        return RoutingResult(specialist=None, escalate=True, reason=reason, log=log)

    # Confidence below threshold — don't auto-draft
    confidence = triage.get("confidence", 0.0)
    if confidence < confidence_threshold:
        reason = (
            f"Confidence {round(confidence * 100)}% is below "
            f"threshold ({round(confidence_threshold * 100)}%)"
        )
        log.append(reason)
        return RoutingResult(specialist=None, escalate=True, reason=reason, log=log)

    # High-urgency billing → always human review
    if triage.get("category") == "billing" and triage.get("urgency") == "high":
        reason = "High-urgency billing tickets require human review"
        log.append(reason)
        return RoutingResult(specialist=None, escalate=True, reason=reason, log=log)

    # Route to specialist
    category = triage.get("category", "general")
    specialist = category if category in VALID_CATEGORIES else "general"
    log.append(f"Routing to specialist: {specialist}")
    return RoutingResult(specialist=specialist, escalate=False, reason=None, log=log)
