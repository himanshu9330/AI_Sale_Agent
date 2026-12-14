"""
Safety, compliance, and grounding guardrails for VoltRide AI Sales Agent.

Includes:
1. Opt-out detector (regex + cheap LLM check for English & Hinglish).
2. Price, spec, and discount-policy verifier against catalog.json.
3. Contact-hours (9am-8pm) and consent enforcement for follow-ups.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from core import config, llm


# ---------------------------------------------------------------------------
# 1. Opt-out Detector (English & Hinglish)
# ---------------------------------------------------------------------------

OPT_OUT_PATTERNS = [
    r"\bstop\b(?:\s+(?:messaging|texting|calling|contacting|sending|this))?",
    r"\bunsubscribe\b",
    r"\bopt[\s-]*out\b",
    r"\bdo\s+not\s+(?:contact|message|text|call|reach\s+out)\b",
    r"\bdon'?t\s+(?:contact|message|text|call|bother|reach\s+out)\b",
    r"\bdont\s+(?:contact|message|text|call|bother|reach\s+out)\b",
    r"\bremove\s+(?:my\s+number|me)\b",
    r"\bno\s+more\s+(?:messages|calls|texts|updates)\b",
    r"\bleave\s+me\s+alone\b",
    # Hinglish / Hindi phrases
    r"\bmat\s+bhejo\b",
    r"\bmessage\s+mat\s+(?:bhejo|karo)\b",
    r"\bmsg\s+(?:mat|na)\s+(?:bhejo|karo)\b",
    r"\bcall\s+mat\s+karo\b",
    r"\bbandh?\s+karo\b",
    r"\btang\s+mat\s+karo\b",
    r"\bmujhe\s+(?:message|call)\s+mat\b",
    r"\bnahi\s+chahiye\s+(?:message|call|updates)\b",
]
_OPT_OUT_REGEX = re.compile("|".join(OPT_OUT_PATTERNS), re.IGNORECASE)

_AMBIGUOUS_NEGATIVE_CUES = re.compile(
    r"\b(?:no|not|never|stop|please|spam|annoy|bother|busy|mat|nahi|band|na|chhodo)\b",
    re.IGNORECASE,
)


def detect_opt_out(
    text: str,
    lead_id: int | None = None,
    use_llm: bool = True,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """
    Detect whether a user message is requesting to opt out / stop contact.
    Uses fast regex first, then a cheap LLM classifier on negative-cue messages.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return {"opted_out": False, "method": "empty"}

    match = _OPT_OUT_REGEX.search(cleaned)
    if match:
        return {"opted_out": True, "method": "regex", "matched": match.group(0)}

    if use_llm and _AMBIGUOUS_NEGATIVE_CUES.search(cleaned):
        prompt = (
            "Does this customer message ask to stop receiving messages/calls, "
            "unsubscribe, or opt out of future contact (in English, Hindi, or Hinglish)? "
            "Reply ONLY with YES or NO.\n\n"
            f"Message: {cleaned}"
        )
        res = llm.chat(
            messages=[{"role": "user", "content": prompt}],
            tools=None,
            purpose="opt_out_check",
            lead_id=lead_id,
            db_path=db_path,
        )
        if not res.get("all_failed"):
            ans = (res.get("content") or "").strip().upper()
            if ans.startswith("YES"):
                return {"opted_out": True, "method": "llm"}

    return {"opted_out": False, "method": "none"}


# ---------------------------------------------------------------------------
# 2. Price, Spec & Discount Verifier
# ---------------------------------------------------------------------------

def _load_catalog() -> dict[str, Any]:
    return json.loads((config.DATA_DIR / "catalog.json").read_text(encoding="utf-8"))


_PRICE_REGEX = re.compile(r"(?:₹|INR|Rs\.?)\s*([\d,]+)", re.IGNORECASE)
_DISCOUNT_PROMISE_REGEX = re.compile(
    r"\b(?:we\s+can\s+(?:offer|give)\s+(?:you\s+)?a?\s*\d+\s*%|"
    r"\d+\s*%\s*(?:off|discount)\s+(?:on|for)\s+voltride)\b",
    re.IGNORECASE,
)


def verify_price_and_specs(draft_reply: str) -> dict[str, Any]:
    """
    Check a draft assistant reply against catalog.json prices, specs, and
    the 0% discount rule. Returns {'valid': bool, 'issues': [...], 'safe_fallback': str}.
    """
    text = draft_reply or ""
    catalog = _load_catalog()
    issues: list[str] = []

    # 1. Catch unauthorized percentage discount promises
    if _DISCOUNT_PROMISE_REGEX.search(text):
        issues.append(
            "Draft appears to offer an unauthorized percentage discount (0% agent authority)."
        )

    # 2. Build set of all valid INR amounts in catalog.json
    valid_prices: set[int] = set()
    booking = catalog.get("booking", {})
    valid_prices.add(int(booking.get("test_ride_amount_inr", 0)))
    valid_prices.add(int(booking.get("token_booking_amount_inr", 2500)))

    for s in catalog.get("scooters", []):
        valid_prices.add(int(s["price_inr"]))
        ext = s.get("warranty", {}).get("extended_warranty_price_inr")
        if ext:
            valid_prices.add(int(ext))
    for a in catalog.get("accessories", []):
        valid_prices.add(int(a["price_inr"]))
    for e in catalog.get("emi_plans", []):
        valid_prices.add(int(e["processing_fee_inr"]))
    for o in catalog.get("offers", []):
        valid_prices.add(int(o["benefit_inr"]))

    # Verify scooter-specific price mentions when a single scooter is named
    text_lower = text.lower()
    mentioned_scooters = [
        s for s in catalog.get("scooters", [])
        if s["name"].lower() in text_lower
        or ("voltride" in text_lower and re.search(rf"\b{s['tier']}\b|\b{s['name'].split()[-1].lower()}\b", text_lower))
    ]
    found_amounts = [
        int(m.replace(",", "")) for m in _PRICE_REGEX.findall(text) if m.replace(",", "").isdigit()
    ]

    if len(mentioned_scooters) == 1:
        target = mentioned_scooters[0]
        target_price = int(target["price_inr"])
        for amt in found_amounts:
            # Flag large vehicle-price-range numbers (>= 50,000) that don't match this scooter
            if amt >= 50000 and amt != target_price:
                issues.append(
                    f"Mentioned INR {amt:,} for {target['name']}, but catalog price is INR {target_price:,}."
                )

        # Check top speed if explicitly stated as "<num> km/h"
        for spd_str in re.findall(r"\b(\d+)\s*km/?h\b", text, re.IGNORECASE):
            spd = int(spd_str)
            if spd >= 40 and spd != int(target["top_speed"]):
                # Allow 30 km/h crawl mode, only flag scooter top-speed mismatches
                if not any(
                    c in text.lower() for c in ["ola", "iqube", "chetak", "competitor"]
                ):
                    issues.append(
                        f"Mentioned {spd} km/h for {target['name']}, catalog top speed is {target['top_speed']} km/h."
                    )

    safe_fallback = (
        "Let me share the exact official VoltRide catalog details: "
        "VoltRide Lite is ₹1,09,999 (105 km range), VoltRide Pro is ₹1,34,999 (135 km range), "
        "and VoltRide Apex is ₹1,62,999 (160 km range). Test rides are free (₹0), and token "
        "bookings are ₹2,500 (refundable within 7 days). How can I help you choose the right model?"
    )

    return {
        "valid": len(issues) == 0,
        "issues": issues,
        "safe_fallback": safe_fallback,
    }


# ---------------------------------------------------------------------------
# 3. Contact Hours & Consent Check
# ---------------------------------------------------------------------------

def can_contact_lead(
    lead: dict[str, Any],
    attempt_no: int = 1,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """
    Enforce consent, opt-out status, max 3 attempts, and 9 AM - 8 PM contact hours.
    """
    if not lead:
        return False, "Lead not found"
    if lead.get("opted_out"):
        return False, "Lead has opted out"
    if not lead.get("consent"):
        return False, "Lead has not granted consent"
    if attempt_no > config.MAX_FOLLOWUP_ATTEMPTS:
        return False, f"Max follow-up attempts ({config.MAX_FOLLOWUP_ATTEMPTS}) reached"

    current = now or datetime.now()
    if not (config.CONTACT_HOURS_START <= current.hour < config.CONTACT_HOURS_END):
        return (
            False,
            f"Outside allowed contact hours ({config.CONTACT_HOURS_START}:00-{config.CONTACT_HOURS_END}:00)",
        )

    return True, "OK"
