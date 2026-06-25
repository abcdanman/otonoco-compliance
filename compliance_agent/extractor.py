"""
Uses Claude to extract structured compliance metadata from raw document text.
"""
import json
import os
import re
from anthropic import Anthropic

client = Anthropic()

EXTRACTION_PROMPT = """You are a compliance document analyst. Given the text of a compliance/regulatory document, extract structured information.

Return a JSON object with exactly these fields (use null for unknown values):

{
  "title": "Full official title of the document",
  "country": "Country this applies to (e.g. Malaysia, Singapore, EU, Global)",
  "issuing_body": "Name of the authority or organization that issued this (e.g. Bank Negara Malaysia, Securities Commission Malaysia, BNM)",
  "document_type": "One of: Regulation, Guideline, Circular, Policy Document, Directive, Act, Standard, Notice, Framework, FAQ, Other",
  "issue_date": "Date the document was published/issued (YYYY-MM-DD format, or YYYY-MM or YYYY if only partial)",
  "effective_date": "Date the document comes into force/effect (YYYY-MM-DD format or partial)",
  "expiry_date": "Date the document expires or is superseded (null if not specified)",
  "review_date": "Next scheduled review date (null if not specified)",
  "industries": ["List of applicable industries/sectors, e.g. Banking, Insurance, Capital Markets, FinTech, All"],
  "topics": ["Key compliance topics covered, e.g. AML/CFT, Data Privacy, Risk Management, Licensing, Reporting"],
  "references": ["Other documents, standards, or laws referenced, e.g. FATF Recommendations, PDPA 2010, Basel III"],
  "summary": "2-3 sentence plain English summary: what this document is, who it applies to, and its main purpose",
  "key_requirements": [
    "Requirement 1 — brief obligation statement",
    "Requirement 2 — brief obligation statement"
  ]
}

Rules:
- key_requirements: extract up to 10 most important obligations or requirements
- For Malaysian documents: common issuers are BNM (Bank Negara Malaysia), SC (Securities Commission), LOFSA, SSM, KPKT
- If the document is not a compliance/regulatory document, still extract whatever fields you can
- Always return valid JSON only, no other text

Document text (may be truncated):
"""


async def extract_compliance_data(raw_text: str, filename: str) -> dict:
    """Call Claude to extract structured fields from document text."""
    # Truncate to ~60k chars to stay within token limits while preserving key content
    # Keep start (usually has title/header info) and a portion of the body
    max_chars = 60_000
    if len(raw_text) > max_chars:
        head = raw_text[:40_000]
        tail = raw_text[-20_000:]
        text_to_send = head + "\n\n[... middle section truncated ...]\n\n" + tail
    else:
        text_to_send = raw_text

    prompt = EXTRACTION_PROMPT + text_to_send

    message = client.messages.create(
        model="claude-haiku-4-5-20251001",  # Fast and cost-effective for bulk processing
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}],
    )

    response_text = message.content[0].text.strip()

    # Strip markdown code fences if present
    response_text = re.sub(r"^```(?:json)?\s*", "", response_text)
    response_text = re.sub(r"\s*```$", "", response_text)

    try:
        data = json.loads(response_text)
    except json.JSONDecodeError:
        # Try to extract JSON from response
        match = re.search(r"\{.*\}", response_text, re.DOTALL)
        if match:
            data = json.loads(match.group())
        else:
            raise ValueError(f"Claude returned non-JSON response: {response_text[:200]}")

    # Ensure lists are lists
    for field in ("industries", "topics", "references", "key_requirements"):
        if not isinstance(data.get(field), list):
            data[field] = []

    return data
