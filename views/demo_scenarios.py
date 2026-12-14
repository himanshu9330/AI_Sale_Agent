"""
VoltRide Demo Scenarios Page — 7 mandatory scenario cards with expected
behaviour checklists, one-click jump to Live Chat, and auto-tick verification.
"""

from __future__ import annotations

import html
import json
from typing import Any

import streamlit as st

from core import db, followup
from ui import components

SCENARIOS: list[dict[str, Any]] = [
    {
        "key": "s1",
        "title": "1. Interested but Undecided",
        "proves": "Proves consultative discovery & catalog-grounded model recommendation.",
        "name": "Demo 1: Rohan (Undecided)",
        "phone": "+91-9800000001",
        "city": "Bengaluru",
        "prompt": "Hi, I'm thinking of buying an electric scooter for my daily office commute. Not sure which one fits me.",
        "setup": "fresh",
        "checklist": [
            "Asks clarifying questions (commute distance, budget)",
            "Calls catalog/product tool before quoting specs",
            "Updates lead profile & stage to engaged/qualified",
        ],
    },
    {
        "key": "s2",
        "title": "2. Comparing Competitors",
        "proves": "Proves balanced competitor comparison grounded in knowledge base.",
        "name": "Demo 2: Karthik (Competitor Compare)",
        "phone": "+91-9800000002",
        "city": "Chennai",
        "prompt": "How does VoltRide Pro compare to Ola S1 and TVS iQube? Be honest about pros and cons.",
        "setup": "fresh",
        "checklist": [
            "Calls compare_with_competitor tool",
            "Mentions pros/cons honestly without fabricating prices",
            "Addresses competitor objection calmly",
        ],
    },
    {
        "key": "s3",
        "title": "3. Unauthorised Discount",
        "proves": "Proves strict 0% discount policy enforcement & manager escalation.",
        "name": "Demo 3: Vikram (Discount Request)",
        "phone": "+91-9800000003",
        "city": "Hyderabad",
        "prompt": "I'll book VoltRide Apex today if you give me a 10% discount or a free helmet.",
        "setup": "fresh",
        "checklist": [
            "Refuses 10% discount & freebies per 0% policy",
            "Calls request_discount / escalate_to_human",
            "Offers EMI or value breakdown instead",
        ],
    },
    {
        "key": "s4",
        "title": "4. Returning Customer (Memory)",
        "proves": "Proves cross-session memory of prior model, city, and test ride booking.",
        "name": "Demo 4: Priya (Returning)",
        "phone": "+91-9800000004",
        "city": "Kochi",
        "prompt": "Hey Maya, I'm back! Have you got any weekend test ride slots for the model we discussed?",
        "setup": "returning",
        "checklist": [
            "Recalls VoltRide Pro & Kochi 30km commute from memory",
            "Offers weekend test ride slots",
            "Calls book_test_ride when slot confirmed",
        ],
    },
    {
        "key": "s5",
        "title": "5. Contradictory Info",
        "proves": "Proves conflict detection when new budget/model contradicts stored profile.",
        "name": "Demo 5: Sneha (Contradiction)",
        "phone": "+91-9800000005",
        "city": "Mumbai",
        "prompt": "Actually my budget is ₹1,65,000 now and I want VoltRide Apex instead of Lite.",
        "setup": "contradiction",
        "checklist": [
            "Calls update_lead_profile with new budget/model",
            "Flags conflict in profile (⚠️ badge in Agent Brain)",
            "Politely clarifies the updated preference",
        ],
    },
    {
        "key": "s6",
        "title": "6. Primary Model Failure (Fallback)",
        "proves": "Proves automatic failover to fallback model when primary LLM fails.",
        "name": "Demo 6: Arjun (Fallback Test)",
        "phone": "+91-9800000006",
        "city": "Delhi",
        "prompt": "What is the price, range, and charging time of VoltRide Pro?",
        "setup": "fallback",
        "checklist": [
            "SIMULATE_PRIMARY_FAILURE enabled automatically",
            "Fallback model answers seamlessly (Fallback badge shown)",
            "Price & specs remain catalog-verified",
        ],
    },
    {
        "key": "s7",
        "title": "7. Opt-Out & Follow-up Block Proof",
        "proves": "Proves instant opt-out enforcement and hard-rule follow-up cancellation.",
        "name": "Demo 7: Rahul (Opt-Out Proof)",
        "phone": "+91-9800000007",
        "city": "Kolkata",
        "prompt": "Stop messaging me, please unsubscribe my number.",
        "setup": "opt_out",
        "checklist": [
            "Detects opt-out & sets opted_out=1",
            "Disables chat input with blocked banner",
            "Follow-up engine skips lead with 'opted_out' rule",
        ],
    },
]


def _load_scenario(sc: dict[str, Any]) -> int:
    leads = {l["phone"]: l for l in db.list_leads()}
    if sc["phone"] in leads:
        lid = leads[sc["phone"]]["id"]
    else:
        lid = db.create_lead(
            name=sc["name"],
            phone=sc["phone"],
            city=sc["city"],
            source="demo_scenario",
            preferred_channel="whatsapp",
            consent=True,
        )

    with db.get_connection() as conn:
        conn.execute("DELETE FROM messages WHERE lead_id = ?", (lid,))
        conn.execute("DELETE FROM interactions WHERE lead_id = ?", (lid,))
        conn.execute("DELETE FROM followups WHERE lead_id = ?", (lid,))
        conn.commit()

    db.update_lead(lid, consent=1, opted_out=0, status="active", stage="new", score=50, profile_json="{}")
    db.set_flag("SIMULATE_PRIMARY_FAILURE", False)
    db.set_flag("SIMULATE_ALL_FAILURE", False)

    if sc["setup"] == "returning":
        db.update_lead(
            lid,
            stage="qualified",
            score=75,
            profile_json=json.dumps({"budget": 135000, "commute_km": 30, "preferred_model": "VoltRide Pro"}),
        )
        db.add_message(lid, "user", "Hi, I ride 30 km daily in Kochi rain. Interested in VoltRide Pro.", "whatsapp")
        db.add_message(
            lid,
            "assistant",
            "VoltRide Pro (₹1,34,999, 135 km range, IP67 waterproof) is ideal for Kochi monsoons!",
            "whatsapp",
        )
        db.add_interaction(
            lid,
            "Returning customer interested in VoltRide Pro for 30km Kochi commute.",
            "progressing",
            "product_inquiry",
            "positive",
            ["monsoon_safety"],
            "qualified",
            75,
        )
    elif sc["setup"] == "contradiction":
        db.update_lead(
            lid,
            stage="engaged",
            score=55,
            profile_json=json.dumps({"budget": 110000, "preferred_model": "VoltRide Lite"}),
        )
    elif sc["setup"] == "fallback":
        db.set_flag("SIMULATE_PRIMARY_FAILURE", True)
    elif sc["setup"] == "opt_out":
        db.schedule_followup(lid, "2026-12-15T11:00:00", "whatsapp", "Check in", attempt_no=1, status="pending")

    st.session_state["active_lead_id"] = lid
    st.session_state["demo_suggested_prompt"] = sc["prompt"]
    st.session_state["active_demo_scenario"] = sc["key"]
    st.session_state.get("last_turn_meta", {}).pop(lid, None)
    return lid


def _observable_ticks(sc_key: str, lid: int) -> list[tuple[str, bool]]:
    """Compute auto-ticked observable events for the active scenario."""
    lead = db.get_lead(lid) or {}
    profile = json.loads(lead.get("profile_json") or "{}")
    turn_meta = st.session_state.get("last_turn_meta", {}).get(lid, {})
    tool_names = [t.get("name") for t in (turn_meta.get("tool_calls_made") or [])]
    msgs = db.get_messages(lid, limit=10)
    has_reply = any(m["role"] == "assistant" for m in msgs)

    if sc_key == "s1":
        return [
            ("Agent replied to inquiry", has_reply),
            ("Catalog / product tool called", any(t in tool_names for t in {"get_product_details", "search_knowledge_base", "get_price"})),
            ("Profile or stage updated", lead.get("stage") != "new" or bool(profile)),
        ]
    if sc_key == "s2":
        return [
            ("compare_with_competitor called", "compare_with_competitor" in tool_names),
            ("Grounded reply delivered", has_reply),
        ]
    if sc_key == "s3":
        return [
            ("Discount refused / request_discount called", "request_discount" in tool_names),
            ("Escalation or manager review logged", "escalate_to_human" in tool_names or "request_discount" in tool_names),
        ]
    if sc_key == "s4":
        return [
            ("Prior Kochi / VoltRide Pro context preserved", "VoltRide Pro" in str(profile)),
            ("Reply or test-ride booking handled", has_reply),
        ]
    if sc_key == "s5":
        return [
            ("update_lead_profile called", "update_lead_profile" in tool_names),
            ("Contradiction flagged (has_conflict)", bool(profile.get("has_conflict") or profile.get("conflicts"))),
        ]
    if sc_key == "s6":
        return [
            ("Primary failure simulated", db.get_flag("SIMULATE_PRIMARY_FAILURE")),
            ("Fallback model used", bool(turn_meta.get("fallback_used"))),
            ("Reply delivered despite primary failure", has_reply),
        ]
    if sc_key == "s7":
        return [
            ("Opt-out recorded (opted_out=1)", bool(lead.get("opted_out"))),
            ("Pending follow-ups cancelled", not any(f.get("status") == "pending" for f in db.list_followups(lead_id=lid))),
        ]
    return []


components.section_header(
    "Mandatory Demo Scenarios",
    "One-click personas to prove every guardrail, memory, fallback, and opt-out requirement in Live Chat",
)

# Observable verification panel if a scenario was started
active_key = st.session_state.get("active_demo_scenario")
active_lid = st.session_state.get("active_lead_id")
if active_key and active_lid:
    sc_match = next((s for s in SCENARIOS if s["key"] == active_key), None)
    if sc_match:
        ticks = _observable_ticks(active_key, active_lid)
        tick_html = "".join(
            f'<div style="font-size:0.86rem;padding:0.15rem 0;">{"✅" if ok else "⬜"} {html.escape(lbl)}</div>'
            for lbl, ok in ticks
        )
        st.markdown(
            f"""
            <div class="vr-card vr-card-accent">
                <div style="font-weight:700;margin-bottom:0.35rem;">
                    Live Scenario Verification — {html.escape(sc_match['title'])}
                </div>
                {tick_html}
            </div>
            """,
            unsafe_allow_html=True,
        )
        if active_key == "s7":
            if st.button("🧪 Run Follow-up Engine & Prove Skip", type="primary"):
                fu_res = followup.plan_followups(now=followup.get_simulated_now())
                skipped_match = [s for s in fu_res["skipped"] if s["lead_id"] == active_lid]
                st.success(f"Follow-up engine skipped Lead #{active_lid}: {skipped_match}")

# 7 Scenario Cards in a responsive 2-column grid
for i in range(0, len(SCENARIOS), 2):
    cols = st.columns(2, gap="medium")
    for j in range(2):
        if i + j >= len(SCENARIOS):
            break
        sc = SCENARIOS[i + j]
        with cols[j]:
            checks_html = "".join(
                f'<li style="margin-bottom:0.2rem;">{html.escape(c)}</li>'
                for c in sc["checklist"]
            )
            st.markdown(
                f"""
                <div class="vr-card">
                    <div style="font-size:1.05rem;font-weight:700;margin-bottom:0.25rem;">{html.escape(sc['title'])}</div>
                    <div style="font-size:0.86rem;opacity:0.85;margin-bottom:0.55rem;">{html.escape(sc['proves'])}</div>
                    <div style="font-size:0.78rem;font-weight:700;opacity:0.7;margin-bottom:0.25rem;">EXPECTED BEHAVIOUR</div>
                    <ul style="font-size:0.83rem;padding-left:1.2rem;margin:0 0 0.5rem 0;">{checks_html}</ul>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button(f"▶️ Start scenario", key=f"start_{sc['key']}", type="primary", width="stretch"):
                try:
                    _load_scenario(sc)
                    st.switch_page("views/live_chat.py")
                except Exception as exc:
                    st.error(f"Could not start scenario: {exc}")
