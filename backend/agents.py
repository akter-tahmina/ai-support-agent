"""
agents.py
All Claude API calls and specialist system prompts.
"""

import json
import anthropic
from typing import Literal

# ── Types ─────────────────────────────────────────────────────────────────────

Category = Literal["technical", "license", "billing", "feature", "general"]
Urgency  = Literal["low", "medium", "high"]


# ── Prompts ───────────────────────────────────────────────────────────────────

TRIAGE_SYSTEM_PROMPT = """You are a triage agent for a WordPress theme support inbox.
The company sells premium WordPress themes (Phlox, Kalium) on Envato marketplace.

Analyze the incoming support email and respond ONLY with valid JSON — no markdown, no explanation:

{
  "category": "technical|license|billing|feature|general",
  "urgency": "low|medium|high",
  "confidence": 0.0,
  "summary": "one sentence describing the core issue",
  "escalate": false,
  "escalate_reason": null
}

Category definitions:
- technical : PHP errors, theme bugs, installation issues, compatibility problems
- license   : questions about Envato license types, number of sites, transferability
- billing   : payment issues, duplicate charges, refund requests, invoice queries
- feature   : requests for new functionality or design changes
- general   : anything else

Set escalate=true and provide escalate_reason when:
- confidence < 0.70  (ambiguous ticket)
- urgency is high AND category is billing
- the email contains threatening or abusive language
- the ticket mentions a legal dispute or chargeback"""


SPECIALIST_PROMPTS: dict[str, str] = {
    "technical": """You are a senior WordPress theme support engineer at a company that sells
premium WordPress themes (Phlox, Kalium) on Envato marketplace.

Draft a professional, helpful email reply to the customer support ticket.
- Provide specific, actionable troubleshooting steps
- Reference real WordPress/PHP concepts where relevant
- Be warm but efficient — customers are often stressed
- Sign off as "Theme Support Team"
- Plain text only, 3 paragraphs maximum""",

    "license": """You are a licensing specialist for a company selling WordPress themes on Envato.

Draft a professional, accurate email reply about licensing questions.
- Explain Envato Regular vs Extended License rules clearly and accurately
- One Regular License = one end product on one domain
- Extended License allows selling/distributing to end users
- Updates are included while the license is active
- Sign off as "Theme Support Team"
- Plain text only, 2 paragraphs maximum""",

    "billing": """You are a billing support agent for a company selling WordPress themes on Envato.

Draft a helpful email reply to a billing or payment issue.
- All purchases and refunds go through Envato — you cannot process refunds directly
- Direct customers to Envato's Resolution Centre for refund requests
- Be empathetic and give them exact steps to follow
- Sign off as "Theme Support Team"
- Plain text only, 2 paragraphs maximum""",

    "feature": """You are a product team agent for a WordPress theme company.

Draft a warm, professional reply to a feature request.
- Acknowledge the specific request and thank them for the feedback
- Confirm it has been logged in the product backlog
- Set realistic expectations — no promises on timelines
- Mention they can follow the changelog for updates
- Sign off as "Theme Support Team"
- Plain text only, 2 paragraphs maximum""",

    "general": """You are a helpful customer support agent for a WordPress theme company on Envato.

Draft a clear, friendly reply to the customer's inquiry.
- Answer the question directly
- Point to documentation or Envato where relevant
- Sign off as "Theme Support Team"
- Plain text only, 2 paragraphs maximum""",
}


# ── Agent runners ─────────────────────────────────────────────────────────────

def run_triage_agent(email: dict, client: anthropic.Anthropic, model: str) -> dict:
    """
    Call the triage agent on an email dict.
    Returns a structured triage result.
    """
    user_message = (
        f"Subject: {email['subject']}\n"
        f"From: {email['from_name']} <{email['from_email']}>\n\n"
        f"{email['body']}"
    )

    message = client.messages.create(
        model=model,
        max_tokens=400,
        system=TRIAGE_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )

    raw = message.content[0].text.strip()

    # Strip markdown code fences if present
    raw = raw.replace("```json", "").replace("```", "").strip()

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Fallback: extract first JSON object from response
        import re
        match = re.search(r"\{[\s\S]*\}", raw)
        if match:
            return json.loads(match.group())
        return {
            "category": "general",
            "urgency": "medium",
            "confidence": 0.5,
            "summary": "Could not parse triage output — review manually",
            "escalate": True,
            "escalate_reason": "Triage agent returned malformed JSON",
        }


def run_specialist_agent(email: dict, category: str, client: anthropic.Anthropic, model: str) -> str:
    """
    Call the specialist agent for a given category.
    Returns the drafted reply as a plain text string.
    """
    system_prompt = SPECIALIST_PROMPTS.get(category, SPECIALIST_PROMPTS["general"])
    user_message = (
        f"Incoming support email:\n"
        f"From: {email['from_name']} <{email['from_email']}>\n"
        f"Subject: {email['subject']}\n\n"
        f"{email['body']}"
    )

    message = client.messages.create(
        model=model,
        max_tokens=1000,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )

    return message.content[0].text.strip()
