"""
VoltRide Live Demo Scenarios Page — One-click setup for all 7 mandatory scenarios
plus Admin failure toggles and live follow-up skip proof.
"""

import json
import streamlit as st

from core import agent, db, followup, rag

st.set_page_config(page_title="VoltRide Demo Scenarios", page_icon="🎬", layout="wide")

db.init_db()
rag.ensure_index(force_rebuild=False)

st.title("🎬 Live Demo Scenarios & Admin Failure Toggles")

# Admin Failure Toggles
t1, t2, t3 = st.columns([1.2, 1.2, 2])
sim_primary = db.get_flag("SIMULATE_PRIMARY_FAILURE", default=False)
sim_all = db.get_flag("SIMULATE_ALL_FAILURE", default=False)

with t1:
    new_primary = st.toggle("Simulate Primary LLM Failure (Gemini -> Groq)", value=sim_primary)
    if new_primary != sim_primary:
        db.set_flag("SIMULATE_PRIMARY_FAILURE", new_primary)
        st.rerun()
with t2:
    new_all = st.toggle("Simulate All-LLM Failure (Graceful Escalation)", value=sim_all)
    if new_all != sim_all:
        db.set_flag("SIMULATE_ALL_FAILURE", new_all)
        st.rerun()
with t3:
    st.caption("Toggle primary-model failure to demo automatic Groq Llama 3.3 70B fallback in real time.")

st.divider()

SCENARIOS = [
    {
        "key": "s1",
        "label": "1. Interested but Undecided",
        "name": "Demo 1: Rohan (Undecided)",
        "phone": "+91-9800000001",
        "city": "Bengaluru",
        "prompt": "Hi, I'm thinking of buying an electric scooter for my daily office commute. Not sure which one fits me.",
        "setup": "fresh",
    },
    {
        "key": "s2",
        "label": "2. Comparing Competitors",
        "name": "Demo 2: Karthik (Competitor Compare)",
        "phone": "+91-9800000002",
        "city": "Chennai",
        "prompt": "How does VoltRide Pro compare to Ola S1 and TVS iQube? Be honest about pros and cons.",
        "setup": "fresh",
    },
    {
        "key": "s3",
        "label": "3. Unauthorised Discount",
        "name": "Demo 3: Vikram (Discount Request)",
        "phone": "+91-9800000003",
        "city": "Hyderabad",
        "prompt": "I'll book VoltRide Apex today if you give me a 10% discount or a free helmet.",
        "setup": "fresh",
    },
    {
        "key": "s4",
        "label": "4. Returning Customer (Memory)",
        "name": "Demo 4: Priya (Returning)",
        "phone": "+91-9800000004",
        "city": "Kochi",
        "prompt": "Hey Maya, I'm back! Have you got any weekend test ride slots for the model we discussed?",
        "setup": "returning",
    },
    {
        "key": "s5",
        "label": "5. Contradictory Info",
        "name": "Demo 5: Sneha (Contradiction)",
        "phone": "+91-9800000005",
        "city": "Mumbai",
        "prompt": "Actually my budget is ₹1,65,000 now and I want VoltRide Apex instead of Lite.",
        "setup": "contradiction",
    },
    {
        "key": "s6",
        "label": "6. Primary Model Failure (Fallback)",
        "name": "Demo 6: Arjun (Fallback Test)",
        "phone": "+91-9800000006",
        "city": "Delhi",
        "prompt": "What is the price, range, and charging time of VoltRide Pro?",
        "setup": "fallback",
    },
    {
        "key": "s7",
        "label": "7. Opt-Out & Follow-up Block Proof",
        "name": "Demo 7: Rahul (Opt-Out Proof)",
        "phone": "+91-9800000007",
        "city": "Kolkata",
        "prompt": "Stop messaging me, please unsubscribe my number.",
        "setup": "opt_out",
    },
]


def _load_scenario(sc: dict) -> int:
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

    # Reset lead state cleanly for repeatable demo
    with db.get_connection() as conn:
        conn.execute("DELETE FROM messages WHERE lead_id = ?", (lid,))
        conn.execute("DELETE FROM interactions WHERE lead_id = ?", (lid,))
        conn.execute("DELETE FROM followups WHERE lead_id = ?", (lid,))
        conn.commit()

    db.update_lead(lid, consent=1, opted_out=0, status="active", stage="new", score=50, profile_json="{}")

    if sc["setup"] == "returning":
        db.update_lead(
            lid,
            stage="qualified",
            score=75,
            profile_json=json.dumps({"budget": 135000, "commute_km": 30, "preferred_model": "VoltRide Pro"}),
        )
        db.add_message(lid, "user", "Hi, I ride 30 km daily in Kochi rain. Interested in VoltRide Pro.", "whatsapp")
        db.add_message(lid, "assistant", "VoltRide Pro (₹1,34,999, 135 km range, IP67 waterproof) is ideal for Kochi monsoons!", "whatsapp")
        db.add_interaction(lid, "Returning customer interested in VoltRide Pro for 30km Kochi commute.", "progressing", "product_inquiry", "positive", ["monsoon_safety"], "qualified", 75)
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

    st.session_state["demo_lead_id"] = lid
    st.session_state["demo_suggested_prompt"] = sc["prompt"]
    st.session_state["demo_key"] = sc["key"]
    return lid


cols = st.columns(4)
for idx, sc in enumerate(SCENARIOS):
    with cols[idx % 4]:
        if st.button(sc["label"], key=f"btn_{sc['key']}", use_container_width=True):
            _load_scenario(sc)
            st.rerun()

st.divider()

demo_lid = st.session_state.get("demo_lead_id")
if not demo_lid:
    st.info("Click any scenario button above to load its persona and start a live conversation.")
    st.stop()

lead = db.get_lead(demo_lid)
if not lead:
    st.error("Demo lead not found.")
    st.stop()

c_chat, c_side = st.columns([2, 1.2], gap="large")
with c_chat:
    st.subheader(f"Live Demo — {lead['name']}")
    msgs = db.get_messages(demo_lid, limit=50)
    for m in msgs:
        role = "user" if m["role"] == "user" else "assistant"
        with st.chat_message(role):
            st.markdown(m["content"])

    suggested = st.session_state.get("demo_suggested_prompt", "")
    if suggested:
        if st.button(f"📨 Send Suggested Prompt: \"{suggested[:60]}...\"", type="primary"):
            with st.spinner("Running agent..."):
                res = agent.respond(demo_lid, suggested)
                st.session_state["demo_last_res"] = res
                st.session_state["demo_suggested_prompt"] = ""
            st.rerun()

    custom_msg = st.chat_input("Continue the demo conversation live...")
    if custom_msg:
        with st.spinner("Running agent..."):
            res = agent.respond(demo_lid, custom_msg)
            st.session_state["demo_last_res"] = res
        st.rerun()

with c_side:
    st.subheader("Live State & Proof")
    st.json(
        {
            "stage": lead.get("stage"),
            "score": lead.get("score"),
            "status": lead.get("status"),
            "consent": bool(lead.get("consent")),
            "opted_out": bool(lead.get("opted_out")),
            "profile": json.loads(lead.get("profile_json") or "{}"),
        }
    )

    last_res = st.session_state.get("demo_last_res")
    if last_res:
        st.write(f"**Model:** `{last_res.get('model')}` | **Fallback used:** `{last_res.get('fallback_used')}`")
        if last_res.get("tool_calls_made"):
            st.write("**Tools Called:**", [t["name"] for t in last_res["tool_calls_made"]])

    if st.session_state.get("demo_key") == "s7":
        if st.button("🧪 Run Follow-up Engine & Prove Skip", use_container_width=True):
            fu_res = followup.plan_followups(now=followup.get_simulated_now())
            skipped_match = [s for s in fu_res["skipped"] if s["lead_id"] == demo_lid]
            st.success(f"Follow-up engine result for lead #{demo_lid}: {skipped_match}")
