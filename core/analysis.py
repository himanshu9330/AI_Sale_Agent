"""
Post-turn conversation analysis for VoltRide AI Sales Agent.

Runs a structured-JSON LLM call after each turn to extract intent, sentiment,
objections, funnel stage, lead score (0-100), disposition, and a one-line
summary, persisting results to `interactions` and updating `leads`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core import db, llm

VALID_STAGES = (
    "new",
    "engaged",
    "qualified",
    "test_ride_booked",
    "negotiation",
    "converted",
    "lost",
)


def _extract_json_block(text: str) -> dict[str, Any] | None:
    """Parse JSON from an LLM response, stripping markdown code fences if present."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            try:
                obj = json.loads(match.group(0))
                return obj if isinstance(obj, dict) else None
            except json.JSONDecodeError:
                return None
    return None


def analyze_turn(
    lead_id: int,
    recent_messages: list[dict[str, Any]],
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """
    Analyze the latest conversation turn and update `interactions` and `leads`.
    """
    lead = db.get_lead(lead_id, db_path=db_path) or {}
    current_stage = lead.get("stage", "new")
    current_score = int(lead.get("score", 50) or 50)

    transcript = "\n".join(
        f"{m.get('role', 'user').upper()}: {m.get('content', '')}"
        for m in recent_messages[-6:]
    )

    prompt = (
        "Analyze this VoltRide EV scooter sales conversation turn and return ONLY "
        "a valid JSON object with these exact keys:\n"
        '- "intent": short snake_case string (e.g. product_inquiry, pricing_emi, '
        "competitor_comparison, discount_request, test_ride_interest, booking_ready, "
        "complaint_escalation, general_chat)\n"
        '- "sentiment": one of "positive", "neutral", "hesitant", "frustrated"\n'
        '- "objections": array of short strings (e.g. ["price", "charging_access"])\n'
        '- "stage": one of "new", "engaged", "qualified", "test_ride_booked", '
        '"negotiation", "converted", "lost"\n'
        '- "score": integer from 0 to 100 reflecting conversion likelihood\n'
        '- "disposition": short snake_case string (e.g. progressing, test_ride_scheduled, '
        "escalated, needs_followup, closed_lost)\n"
        '- "summary": concise one-line summary of the turn\n\n'
        f"Current lead stage: {current_stage} | Current score: {current_score}\n"
        f"Recent messages:\n{transcript}"
    )

    res = llm.chat(
        messages=[{"role": "user", "content": prompt}],
        tools=None,
        purpose="turn_analysis",
        lead_id=lead_id,
        db_path=db_path,
    )

    parsed = _extract_json_block(res.get("content", "")) if not res.get("all_failed") else None
    if not parsed:
        parsed = {
            "intent": "general_chat",
            "sentiment": "neutral",
            "objections": [],
            "stage": "engaged" if current_stage == "new" else current_stage,
            "score": current_score,
            "disposition": "progressing",
            "summary": "Customer interacted with VoltRide advisor.",
        }

    stage = str(parsed.get("stage", current_stage)).strip().lower()
    if stage not in VALID_STAGES:
        stage = current_stage if current_stage in VALID_STAGES else "engaged"

    # Preserve test_ride_booked / converted if already achieved via tool call
    if current_stage in {"test_ride_booked", "converted"} and stage in {"new", "engaged", "qualified"}:
        stage = current_stage

    try:
        score = max(0, min(100, int(parsed.get("score", current_score))))
    except (TypeError, ValueError):
        score = current_score

    objections = parsed.get("objections") or []
    if not isinstance(objections, list):
        objections = [str(objections)]

    intent = str(parsed.get("intent", "general_chat"))
    sentiment = str(parsed.get("sentiment", "neutral"))
    disposition = str(parsed.get("disposition", "progressing"))
    summary = str(parsed.get("summary", "Conversation turn logged."))

    db.add_interaction(
        lead_id=lead_id,
        summary=summary,
        disposition=disposition,
        intent=intent,
        sentiment=sentiment,
        objections=objections,
        stage_after=stage,
        score_after=score,
        db_path=db_path,
    )
    db.update_lead(lead_id, db_path=db_path, stage=stage, score=score)

    return {
        "intent": intent,
        "sentiment": sentiment,
        "objections": objections,
        "stage": stage,
        "score": score,
        "disposition": disposition,
        "summary": summary,
    }


def summarize_session(
    lead_id: int,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Generate and persist a final session summary when the user ends a chat session."""
    messages = db.get_messages(lead_id, limit=30, db_path=db_path)
    if not messages:
        return {"summary": "No messages in session.", "disposition": "no_activity"}

    result = analyze_turn(lead_id=lead_id, recent_messages=messages, db_path=db_path)
    result["disposition"] = "session_ended"
    db.add_interaction(
        lead_id=lead_id,
        summary=f"[Session Summary] {result['summary']}",
        disposition="session_ended",
        intent=result["intent"],
        sentiment=result["sentiment"],
        objections=result["objections"],
        stage_after=result["stage"],
        score_after=result["score"],
        db_path=db_path,
    )
    return result
