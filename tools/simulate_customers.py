"""
Simulate 16 diverse customer conversations against the VoltRide AI Sales Agent
to populate SQLite for the Dashboard, CRM, and Management Reports.

Uses live `agent.respond()` (with LLM-played customer personas when API keys are
configured, or realistic multi-turn scripted personas + deterministic fallback
when running offline without API keys).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

# Ensure project root is on sys.path when run as `python tools/simulate_customers.py`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import agent, config, db, followup, rag, reporting, tools


PERSONA_SCRIPTS: list[dict] = [
    {
        "phone": "+91-9000000001",
        "turns": [
            "Hi! I commute 35 km daily in Bengaluru. Comparing VoltRide Pro vs Ola S1 — what's the price and real range of Pro?",
            "Nice, ₹1,34,999 works for me. Can we book a test ride this Saturday at 11 AM at Indiranagar?",
        ],
        "outcome": "test_ride",
        "model": "vr-pro",
        "slot": ("2026-12-19", "11:00 AM", "Indiranagar EC"),
    },
    {
        "phone": "+91-9000000002",
        "turns": [
            "I live in Kochi and worry about monsoon waterlogging and home charging. Can VoltRide Lite handle rain?",
            "Can I charge it on a normal 5A socket at home?",
        ],
        "outcome": "qualified",
        "model": "vr-lite",
        "objections": ["monsoon_safety", "home_charging"],
    },
    {
        "phone": "+91-9000000003",
        "turns": [
            "Looking at VoltRide Apex. Does it have Dual-Channel ABS and what's the price?",
            "Awesome, book a test ride for Sunday 4 PM at Baner Pune and I'd like to reserve with token booking.",
        ],
        "outcome": "converted",
        "model": "vr-apex",
        "slot": ("2026-12-20", "4:00 PM", "Baner EC"),
    },
    {
        "phone": "+91-9000000004",
        "turns": [
            "I stay in a Mumbai apartment. Will my RWA allow basement charging?",
        ],
        "outcome": "engaged",
        "model": "vr-pro",
        "objections": ["apartment_charging"],
    },
    {
        "phone": "+91-9000000005",
        "turns": [
            "What would the 24-month EMI be for VoltRide Pro with ₹35,000 down payment?",
            "Can you give me a 10% corporate discount on top of that?",
        ],
        "outcome": "discount_refused",
        "model": "vr-pro",
        "objections": ["price"],
    },
    {
        "phone": "+91-9000000006",
        "turns": [
            "Hi, looking for VoltRide Lite for college commute. Price is a bit high compared to petrol.",
            "Okay, let me think and get back next month.",
        ],
        "outcome": "lost_timing",
        "model": "vr-lite",
        "objections": ["price", "timing"],
    },
    {
        "phone": "+91-9000000007",
        "turns": [
            "How does VoltRide Pro compare to TVS iQube S on service network and speed?",
            "Let's book a test ride in Coimbatore on Monday 10 AM.",
        ],
        "outcome": "test_ride",
        "model": "vr-pro",
        "slot": ("2026-12-21", "10:00 AM", "RS Puram EC"),
    },
    {
        "phone": "+91-9000000009",
        "turns": [
            "Delhi ki garmi mein battery range kam hoti hai kya? Aur warranty kitni hai?",
        ],
        "outcome": "qualified",
        "model": "vr-apex",
        "objections": ["summer_range", "battery_warranty"],
    },
    {
        "phone": "+91-9000000010",
        "turns": [
            "I have a 2016 Honda Activa to trade in. Do I get an exchange bonus on VoltRide Pro?",
            "Great! Book my test ride at Trivandrum EC tomorrow 3 PM.",
        ],
        "outcome": "test_ride",
        "model": "vr-pro",
        "slot": ("2026-12-15", "3:00 PM", "Kazhakootam EC"),
    },
    {
        "phone": "+91-9000000011",
        "turns": [
            "Is the ₹2,500 token booking refundable if I change my mind?",
        ],
        "outcome": "qualified",
        "model": "vr-pro",
        "objections": ["booking_refund"],
    },
    {
        "phone": "+91-9000000014",
        "turns": [
            "Want to test ride VoltRide Apex this weekend in Mysuru!",
        ],
        "outcome": "test_ride",
        "model": "vr-apex",
        "slot": ("2026-12-19", "10:30 AM", "Mysuru EC"),
    },
    {
        "phone": "+91-9000000015",
        "turns": [
            "What is the annual maintenance cost for VoltRide Lite?",
            "Actually I bought an Ola S1 yesterday, thanks.",
        ],
        "outcome": "lost_competitor",
        "model": "vr-lite",
        "objections": ["competitor"],
    },
    {
        "phone": "+91-9000000016",
        "turns": [
            "Tell me about the Smart Halo Helmet price and VoltRide Apex features.",
        ],
        "outcome": "engaged",
        "model": "vr-apex",
    },
    {
        "phone": "+91-9000000017",
        "turns": [
            "Bajaj Chetak vs VoltRide Lite — which is better for 36-month EMI?",
        ],
        "outcome": "qualified",
        "model": "vr-lite",
        "objections": ["price"],
    },
    {
        "phone": "+91-9000000018",
        "turns": [
            "How much is the 8-year extended warranty on VoltRide Pro and what about resale value?",
            "This is taking too long, please connect me to a human manager immediately.",
        ],
        "outcome": "escalated",
        "model": "vr-pro",
        "objections": ["resale_value"],
    },
    {
        "phone": "+91-9000000019",
        "turns": [
            "Stop messaging me, mat bhejo please.",
        ],
        "outcome": "opted_out",
        "model": "vr-pro",
    },
]


def _seed_offline_turn(lead_id: int, script: dict) -> None:
    """Populate realistic DB state for a persona when no live LLM API key is available."""
    lead = db.get_lead(lead_id)
    ch = lead.get("preferred_channel", "whatsapp") if lead else "whatsapp"
    model = script["model"]
    price_info = tools.get_price(model)
    price_inr = price_info.get("price_inr", 134999)
    name = price_info.get("name", "VoltRide Pro")

    for msg in script["turns"]:
        db.add_message(lead_id, "user", msg, channel=ch)
        db.log_llm_call(lead_id, "sales_chat", config.LLM_PRIMARY_MODEL, 420.0, 380, 95, 0.000114, True)

    outcome = script["outcome"]
    objs = script.get("objections", [])

    if outcome == "opted_out":
        db.mark_opted_out(lead_id)
        reply = "Understood — I've recorded your opt-out and cancelled all future messages from VoltRide."
        db.add_message(lead_id, "assistant", reply, channel=ch)
        db.add_interaction(lead_id, "Lead opted out of future contact.", "opted_out", "opt_out", "neutral", [], "lost", 0)
        db.update_lead(lead_id, stage="lost", score=0)
        return

    if outcome == "test_ride":
        d, t, loc = script["slot"]
        tools.book_test_ride(lead_id, d, t, loc, model_id=model)
        reply = f"Great! Your free test ride for {name} (INR {price_inr:,}) is confirmed for {d} at {t} ({loc})."
        db.add_message(lead_id, "assistant", reply, channel=ch)
        db.add_interaction(lead_id, f"Booked {name} test ride at {loc}.", "test_ride_scheduled", "test_ride_interest", "positive", objs, "test_ride_booked", 85)
        db.update_lead(lead_id, stage="test_ride_booked", score=85)
    elif outcome == "converted":
        d, t, loc = script["slot"]
        tools.book_test_ride(lead_id, d, t, loc, model_id=model)
        db.create_appointment(lead_id, "token_booking", f"{d} {t}", status="confirmed", model_id=model, amount_inr=2500, notes="Refundable token booking")
        reply = f"Your {name} test ride and refundable INR 2,500 token booking are confirmed!"
        db.add_message(lead_id, "assistant", reply, channel=ch)
        db.add_interaction(lead_id, f"Completed token booking for {name}.", "converted", "booking_ready", "positive", objs, "converted", 98)
        db.update_lead(lead_id, stage="converted", status="converted", score=98)
    elif outcome == "discount_refused":
        tools.request_discount(lead_id, "10%", "Corporate discount requested")
        reply = f"{name} is INR {price_inr:,}. I have 0% discount authority, but you can avail our INR 5,000 Exchange Bonus or INR 10,000 State EV Subsidy. Would you like me to escalate to a manager?"
        db.add_message(lead_id, "assistant", reply, channel=ch)
        db.add_interaction(lead_id, "Refused 10% discount; shared official offers.", "progressing", "discount_request", "hesitant", objs, "negotiation", 65)
        db.update_lead(lead_id, stage="negotiation", score=65)
    elif outcome == "escalated":
        tools.escalate_to_human(lead_id, "Customer requested human manager", urgency="high")
        reply = "I've escalated your request to a VoltRide human sales manager who will reach out shortly."
        db.add_message(lead_id, "assistant", reply, channel=ch)
        db.add_interaction(lead_id, "Escalated to human manager.", "escalated", "complaint_escalation", "frustrated", objs, "negotiation", 60)
    elif outcome.startswith("lost_"):
        reason = outcome.replace("lost_", "")
        db.add_message(lead_id, "assistant", "Thank you for considering VoltRide. Feel free to reach out anytime!", channel=ch)
        db.add_interaction(lead_id, f"Lead closed lost due to {reason}.", f"lost_{reason}", "lost", "neutral", objs, "lost", 15)
        db.update_lead(lead_id, stage="lost", status="lost", score=15)
    else:
        stage = "qualified" if outcome == "qualified" else "engaged"
        score = 72 if outcome == "qualified" else 58
        reply = f"{name} is priced at INR {price_inr:,} ex-showroom. Would you like to schedule a free 20-minute test ride?"
        db.add_message(lead_id, "assistant", reply, channel=ch)
        db.add_interaction(lead_id, f"Discussed {name} specs and objections.", "progressing", "product_inquiry", "positive", objs, stage, score)
        db.update_lead(lead_id, stage=stage, score=score)


def run_simulation() -> None:
    db.init_db()
    db.seed_leads()
    rag.ensure_index(force_rebuild=False)

    leads_by_phone = {l["phone"]: l for l in db.list_leads()}
    use_live_llm = bool(config.OPENROUTER_API_KEY or config.GOOGLE_API_KEY or config.GROQ_API_KEY)
    print(f"Running simulation on {len(PERSONA_SCRIPTS)} leads (live_llm={use_live_llm})...")

    for script in PERSONA_SCRIPTS:
        lead = leads_by_phone.get(script["phone"])
        if not lead:
            continue
        lid = lead["id"]
        if db.get_messages(lid, limit=1):
            continue  # Skip already simulated leads

        if use_live_llm:
            for msg in script["turns"]:
                agent.respond(lid, msg)
        else:
            _seed_offline_turn(lid, script)

    rep = reporting.generate_and_save_report()
    print(f"Simulation complete. Generated report: {rep['md_path']} & {rep['pdf_path']}")


if __name__ == "__main__":
    run_simulation()
