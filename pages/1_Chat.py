"""
VoltRide Sales Chat Page — WhatsApp-style consultative chat + live CRM side panel.
"""

import json
import streamlit as st

from core import agent, analysis, db, rag

st.set_page_config(page_title="VoltRide Sales Chat", page_icon="💬", layout="wide")


@st.cache_resource
def _init() -> None:
    db.init_db()
    db.seed_leads()
    rag.ensure_index(force_rebuild=False)


_init()

st.title("💬 VoltRide Sales Chat")

leads = db.list_leads()
if not leads:
    st.warning("No leads found in database.")
    st.stop()

# Top bar: select existing lead or create a new one
col_sel, col_new = st.columns([2, 1])
with col_sel:
    lead_options = {
        f"#{l['id']} — {l['name']} ({l['city'] or 'N/A'}) [{l['stage']}]": l["id"]
        for l in leads
    }
    selected_label = st.selectbox("Select Lead", list(lead_options.keys()))
    lead_id = lead_options[selected_label]

with col_new:
    with st.expander("➕ Create New Lead"):
        with st.form("new_lead_form", clear_on_submit=True):
            n_name = st.text_input("Name")
            n_phone = st.text_input("Synthetic Phone", value="+91-9000099999")
            n_city = st.text_input("City", value="Bengaluru")
            n_channel = st.selectbox("Preferred Channel", ["whatsapp", "sms", "email"])
            n_consent = st.checkbox("Marketing Consent", value=True)
            if st.form_submit_button("Create Lead"):
                if n_name.strip() and n_phone.strip():
                    new_id = db.create_lead(
                        name=n_name.strip(),
                        phone=n_phone.strip(),
                        city=n_city.strip(),
                        source="chat_ui",
                        preferred_channel=n_channel,
                        consent=n_consent,
                    )
                    st.success(f"Created lead #{new_id}")
                    st.rerun()
                else:
                    st.error("Name and phone are required.")

lead = db.get_lead(lead_id)
if not lead:
    st.error("Lead not found.")
    st.stop()

# Session state for latest turn metadata
if "last_turn_meta" not in st.session_state:
    st.session_state["last_turn_meta"] = {}

chat_col, side_col = st.columns([2.2, 1.3], gap="large")

with chat_col:
    st.subheader(f"WhatsApp Thread — {lead['name']}")
    if lead.get("opted_out"):
        st.error("🚫 This lead has OPTED OUT. All outbound messages and follow-ups are blocked.")
    elif not lead.get("consent"):
        st.warning("⚠️ This lead has consent=false. Proactive follow-ups are blocked.")

    messages = db.get_messages(lead_id, limit=50)
    chat_box = st.container(height=460)
    with chat_box:
        if not messages:
            st.info("No messages yet. Send a message below to start the conversation.")
        for m in messages:
            role = "user" if m["role"] == "user" else "assistant"
            avatar = "🧑" if role == "user" else "⚡"
            with st.chat_message(role, avatar=avatar):
                st.markdown(m["content"])
                st.caption(f"{m.get('channel', 'whatsapp')} • {m.get('ts', '')}")

    user_input = st.chat_input("Type customer message...")
    if user_input:
        with st.spinner("Maya is thinking..."):
            res = agent.respond(lead_id=lead_id, user_message=user_input)
            st.session_state["last_turn_meta"][lead_id] = res
        st.rerun()

with side_col:
    st.subheader("Live Lead Intelligence")
    lead = db.get_lead(lead_id) or lead
    profile = json.loads(lead.get("profile_json") or "{}")
    interactions = db.get_interactions(lead_id=lead_id)
    latest_ix = interactions[0] if interactions else {}
    turn_meta = st.session_state["last_turn_meta"].get(lead_id, {})

    m1, m2 = st.columns(2)
    m1.metric("Stage", lead.get("stage", "new"))
    m2.metric("Lead Score", f"{lead.get('score', 0)}/100")

    m3, m4 = st.columns(2)
    m3.metric("Intent", latest_ix.get("intent", "—"))
    m4.metric("Sentiment", latest_ix.get("sentiment", "—"))

    if turn_meta:
        model_tag = turn_meta.get("model", "—")
        if turn_meta.get("fallback_used"):
            st.caption(f"Model: `{model_tag}` (Fallback used)")
        else:
            st.caption(f"Model: `{model_tag}`")

    st.markdown("**Lead Profile**")
    st.json(
        {
            "city": lead.get("city"),
            "channel": lead.get("preferred_channel"),
            "status": lead.get("status"),
            "consent": bool(lead.get("consent")),
            "opted_out": bool(lead.get("opted_out")),
            **profile,
        }
    )

    if latest_ix:
        st.markdown("**Latest Interaction Summary**")
        st.info(latest_ix.get("summary", ""))

    st.markdown("**Latest Turn Tool Calls**")
    tool_calls = turn_meta.get("tool_calls_made") or []
    if not tool_calls:
        st.caption("No tool calls in the latest turn.")
    else:
        for i, tc in enumerate(tool_calls, 1):
            with st.expander(f"{i}. {tc['name']}"):
                st.write("Arguments:", tc.get("arguments"))
                st.write("Result:", tc.get("result"))

    st.divider()
    if st.button("End Session & Save Summary", use_container_width=True):
        summary_res = analysis.summarize_session(lead_id)
        st.success(f"Session summary saved: {summary_res.get('summary')}")
        st.rerun()
