"""
VoltRide AI Sales Agent — Streamlit Entry Point.
"""

import streamlit as st

from core import config, db, followup, rag

st.set_page_config(
    page_title="VoltRide AI Sales Agent",
    page_icon="⚡",
    layout="wide",
)


@st.cache_resource
def _bootstrap() -> None:
    """Initialize SQLite DB, seed synthetic leads, ensure ChromaDB index, and start scheduler."""
    db.init_db()
    db.seed_leads()
    rag.ensure_index(force_rebuild=False)
    followup.start_scheduler(interval_minutes=3)


_bootstrap()

st.title("⚡ VoltRide AI Sales Agent")
st.caption("Consultative EV Two-Wheeler Sales Advisor • Powered by Gemini Flash + Groq Fallback")

leads = db.list_leads()
appointments = db.list_appointments()
calls = db.list_llm_calls(limit=500)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Leads", len(leads))
c2.metric("Test Rides / Bookings", len(appointments))
c3.metric("Opted-Out Leads", sum(1 for l in leads if l.get("opted_out")))
c4.metric("LLM Calls Logged", len(calls))

st.markdown(
    """
Use the sidebar navigation to open:
- **Chat (`1_Chat`)**: Live WhatsApp-style AI sales conversation with real-time profile, intent/sentiment, and tool-call inspection.
- *(Additional CRM, Follow-ups, Analytics, and Admin/Eval pages will be added in upcoming phases.)*
"""
)

with st.expander("System Configuration Status"):
    st.write(
        {
            "primary_model": config.LLM_PRIMARY_MODEL,
            "fallback_model": config.LLM_FALLBACK_MODEL,
            "google_api_key_set": bool(config.GOOGLE_API_KEY),
            "groq_api_key_set": bool(config.GROQ_API_KEY),
            "simulate_primary_failure": db.get_flag("SIMULATE_PRIMARY_FAILURE"),
            "simulate_all_failure": db.get_flag("SIMULATE_ALL_FAILURE"),
        }
    )
