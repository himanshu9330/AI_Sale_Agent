"""
Follow-up planning, simulated clock, and APScheduler runner for VoltRide.

Enforces all hard compliance rules BEFORE invoking the LLM planner:
- Skip if opted_out or consent is False
- Skip if status/stage is converted or lost
- Skip outside 9:00 AM - 8:00 PM contact hours
- Max 3 follow-up attempts (mark lead lost as no_response after 3)
- Minimum 24-hour gap after an unanswered attempt
- Respect lead's preferred_channel
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from core import config, db, guardrails, llm

VALID_LOST_REASONS = ("price", "competitor", "timing", "no_response", "not_interested")

_SCHEDULER: Any = None


# ---------------------------------------------------------------------------
# Simulated Clock (persisted in SQLite settings)
# ---------------------------------------------------------------------------

def get_simulated_now(db_path: Path | str | None = None) -> datetime:
    """Return current local datetime shifted by SIMULATED_OFFSET_HOURS."""
    raw = db.get_setting("SIMULATED_OFFSET_HOURS", default="0", db_path=db_path)
    try:
        offset_hours = float(raw or 0.0)
    except ValueError:
        offset_hours = 0.0
    return datetime.now() + timedelta(hours=offset_hours)


def advance_simulated_time(hours: float, db_path: Path | str | None = None) -> datetime:
    """Advance the simulated clock by `hours` and return the new simulated time."""
    raw = db.get_setting("SIMULATED_OFFSET_HOURS", default="0", db_path=db_path)
    try:
        current_offset = float(raw or 0.0)
    except ValueError:
        current_offset = 0.0
    new_offset = current_offset + float(hours)
    db.set_setting("SIMULATED_OFFSET_HOURS", str(new_offset), db_path=db_path)
    return datetime.now() + timedelta(hours=new_offset)


def reset_simulated_time(db_path: Path | str | None = None) -> datetime:
    """Reset simulated clock offset back to 0."""
    db.set_setting("SIMULATED_OFFSET_HOURS", "0", db_path=db_path)
    return datetime.now()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_dt(ts_str: str | None) -> datetime | None:
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        return dt.replace(tzinfo=None)
    except ValueError:
        return None


def _extract_json(text: str) -> dict[str, Any] | None:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except json.JSONDecodeError:
                return None
    return None


def _catalog_facts_summary() -> str:
    """Compact canonical catalog summary for grounding follow-up messages."""
    cat = json.loads((config.DATA_DIR / "catalog.json").read_text(encoding="utf-8"))
    lines = [
        f"- {s['name']}: INR {s['price_inr']:,}, {s['range_km']} km range, {s['top_speed']} km/h top speed"
        for s in cat.get("scooters", [])
    ]
    for o in cat.get("offers", []):
        lines.append(f"- Offer: {o['name']} (INR {o['benefit_inr']:,})")
    booking = cat.get("booking", {})
    lines.append(
        f"- Test Ride: INR {booking.get('test_ride_amount_inr', 0)} | "
        f"Token Booking: INR {booking.get('token_booking_amount_inr', 2500)} (refundable)"
    )
    return "\n".join(lines)


def _mark_lead_lost(
    lead_id: int,
    reason: str,
    db_path: Path | str | None = None,
) -> None:
    clean_reason = reason if reason in VALID_LOST_REASONS else "no_response"
    db.update_lead(lead_id, db_path=db_path, status="lost", stage="lost")
    db.add_interaction(
        lead_id=lead_id,
        summary=f"Lead marked lost ({clean_reason}).",
        disposition=f"lost_{clean_reason}",
        intent="lost",
        sentiment="neutral",
        objections=[clean_reason],
        stage_after="lost",
        score_after=0,
        db_path=db_path,
    )


# ---------------------------------------------------------------------------
# Follow-up Engine
# ---------------------------------------------------------------------------

def plan_followups(
    now: datetime | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """
    Evaluate all leads against hard compliance rules, then run the LLM planner
    for eligible leads to send/schedule personalized follow-ups, escalate, or close.
    """
    current_now = now or get_simulated_now(db_path=db_path)
    leads = db.list_leads(db_path=db_path)

    report: dict[str, Any] = {
        "timestamp": current_now.isoformat(timespec="seconds"),
        "evaluated": len(leads),
        "skipped": [],
        "sent": [],
        "escalated": [],
        "marked_lost": [],
    }

    for lead in leads:
        lid = int(lead["id"])
        name = lead.get("name", f"Lead #{lid}")

        # HARD RULE 1 & 2: Opt-out, consent, and terminal statuses
        if lead.get("opted_out") or not lead.get("consent"):
            report["skipped"].append({"lead_id": lid, "name": name, "reason": "opted_out_or_no_consent"})
            continue
        if lead.get("status") in {"converted", "lost", "opted_out", "no_consent", "escalated"} or lead.get("stage") in {"converted", "lost"}:
            report["skipped"].append({"lead_id": lid, "name": name, "reason": f"terminal_status:{lead.get('status')}/{lead.get('stage')}"})
            continue

        # HARD RULE 3: Contact hours 9 AM - 8 PM
        if not (config.CONTACT_HOURS_START <= current_now.hour < config.CONTACT_HOURS_END):
            report["skipped"].append({"lead_id": lid, "name": name, "reason": "outside_contact_hours"})
            continue

        # Check existing follow-ups for this lead
        lead_followups = db.list_followups(lead_id=lid, db_path=db_path)
        sent_attempts = [f for f in lead_followups if f.get("status") == "sent"]
        attempt_count = len(sent_attempts)

        # HARD RULE 4: Max 3 attempts -> mark lost (no_response)
        if attempt_count >= config.MAX_FOLLOWUP_ATTEMPTS:
            _mark_lead_lost(lid, "no_response", db_path=db_path)
            report["marked_lost"].append({"lead_id": lid, "name": name, "reason": "no_response"})
            continue

        # HARD RULE 5: Minimum 24h gap after last unanswered attempt
        if sent_attempts:
            last_fu = sent_attempts[-1]
            last_dt = _parse_dt(last_fu.get("scheduled_for"))
            if last_dt is not None and (current_now - last_dt) < timedelta(hours=24):
                report["skipped"].append({"lead_id": lid, "name": name, "reason": "cooldown_24h"})
                continue

        # Passed all HARD rules -> call LLM planner
        interactions = db.get_interactions(lead_id=lid, db_path=db_path)
        summaries = [ix.get("summary", "") for ix in interactions[:3]]
        objections = []
        for ix in interactions[:3]:
            try:
                objections.extend(json.loads(ix.get("objections_json") or "[]"))
            except json.JSONDecodeError:
                pass

        preferred_ch = lead.get("preferred_channel") or "whatsapp"
        planner_prompt = (
            "You are a VoltRide sales follow-up planner. Decide the next action for this lead "
            "and return ONLY valid JSON with these exact keys:\n"
            '{"should_follow_up": bool, "when": "ISO datetime or now", '
            f'"channel": "{preferred_ch}", "message_context": "short topic", '
            '"reason": "short reason", "escalate_to_human": bool, "give_up": bool}\n\n'
            "Rules:\n"
            "- Set escalate_to_human=true for hot leads (score>=75) that stalled, angry leads, or special requests.\n"
            "- Set give_up=true only on clear rejection (reason in: price, competitor, timing, no_response, not_interested).\n"
            f"Lead: {name} | City: {lead.get('city')} | Stage: {lead.get('stage')} | Score: {lead.get('score')}\n"
            f"Profile: {lead.get('profile_json')}\n"
            f"Prior Attempts: {attempt_count}/{config.MAX_FOLLOWUP_ATTEMPTS}\n"
            f"Summaries: {summaries}\n"
            f"Objections: {list(set(objections))}"
        )

        plan_res = llm.chat(
            messages=[{"role": "user", "content": planner_prompt}],
            tools=None,
            purpose="followup_planner",
            lead_id=lid,
            db_path=db_path,
        )
        plan = _extract_json(plan_res.get("content", "")) or {
            "should_follow_up": True,
            "when": current_now.isoformat(timespec="seconds"),
            "channel": preferred_ch,
            "message_context": "Check in on scooter interest and offer a free test ride.",
            "reason": "proactive_nudge",
            "escalate_to_human": False,
            "give_up": False,
        }

        if plan.get("give_up"):
            lost_reason = str(plan.get("reason", "not_interested")).lower()
            _mark_lead_lost(lid, lost_reason, db_path=db_path)
            report["marked_lost"].append({"lead_id": lid, "name": name, "reason": lost_reason})
            continue

        if plan.get("escalate_to_human"):
            esc_reason = str(plan.get("reason", "Stalled hot lead or special request"))
            db.create_escalation(lid, reason=f"[Followup Planner] {esc_reason}", db_path=db_path)
            db.update_lead(lid, db_path=db_path, status="escalated")
            report["escalated"].append({"lead_id": lid, "name": name, "reason": esc_reason})
            continue

        if not plan.get("should_follow_up"):
            report["skipped"].append({"lead_id": lid, "name": name, "reason": plan.get("reason", "planner_deferred")})
            continue

        # Generate personalized follow-up message grounded in catalog facts
        msg_prompt = (
            f"Write a short, warm, non-pushy {preferred_ch} follow-up message (2-3 sentences) "
            f"for {name} from VoltRide.\n"
            f"Context: {plan.get('message_context')}\n"
            f"Use ONLY these verified catalog facts (0% discount authority):\n"
            f"{_catalog_facts_summary()}"
        )
        msg_res = llm.chat(
            messages=[{"role": "user", "content": msg_prompt}],
            tools=None,
            purpose="followup_message",
            lead_id=lid,
            db_path=db_path,
        )
        draft = (msg_res.get("content") or "").strip()
        if not draft or msg_res.get("all_failed"):
            draft = (
                f"Hi {name}, checking in from VoltRide! Would you like to book a free "
                "20-minute test ride of the VoltRide Pro (₹1,34,999, 135 km range) this week?"
            )

        check = guardrails.verify_price_and_specs(draft)
        if not check["valid"]:
            draft = check["safe_fallback"]

        # Store in followups and append outbound message
        next_attempt = attempt_count + 1
        fu_id = db.schedule_followup(
            lead_id=lid,
            scheduled_for=current_now.isoformat(timespec="seconds"),
            channel=preferred_ch,
            context=str(plan.get("message_context", "")),
            attempt_no=next_attempt,
            reason=str(plan.get("reason", "scheduled_followup")),
            status="sent",
            db_path=db_path,
        )
        db.add_message(lid, "assistant", draft, channel=preferred_ch, db_path=db_path)
        report["sent"].append(
            {
                "followup_id": fu_id,
                "lead_id": lid,
                "name": name,
                "channel": preferred_ch,
                "attempt_no": next_attempt,
                "reason": plan.get("reason", ""),
            }
        )

    return report


# ---------------------------------------------------------------------------
# APScheduler Integration
# ---------------------------------------------------------------------------

def start_scheduler(interval_minutes: int = 3) -> Any:
    """Start a singleton BackgroundScheduler for follow-ups and daily reports."""
    global _SCHEDULER
    if _SCHEDULER is not None and getattr(_SCHEDULER, "running", False):
        return _SCHEDULER

    from apscheduler.schedulers.background import BackgroundScheduler
    from core import reporting

    scheduler = BackgroundScheduler(daemon=True)
    scheduler.add_job(
        plan_followups,
        "interval",
        minutes=interval_minutes,
        id="voltride_followup_job",
        replace_existing=True,
    )
    scheduler.add_job(
        reporting.generate_and_save_report,
        "cron",
        hour=20,
        minute=5,
        id="voltride_daily_report_job",
        replace_existing=True,
    )
    scheduler.start()
    _SCHEDULER = scheduler
    return _SCHEDULER
