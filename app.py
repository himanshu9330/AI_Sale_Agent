"""
VoltRide AI Sales Agent — Streamlit Application Shell & Navigation.
"""

from __future__ import annotations

import streamlit as st

from core import db, followup, rag
from ui import theme

st.set_page_config(
    layout="wide",
    page_title="VoltRide AI Sales Agent",
    page_icon="⚡",
)


@st.cache_resource
def _bootstrap() -> None:
    """Initialize SQLite DB, seed synthetic leads, ensure ChromaDB index, and start scheduler."""
    db.init_db()
    db.seed_leads()
    rag.ensure_index(force_rebuild=False)
    followup.start_scheduler(interval_minutes=3)


_bootstrap()
theme.apply_theme()

pg = st.navigation(
    {
        "Sales": [
            st.Page("views/live_chat.py", title="Live Chat", icon="💬", default=True),
            st.Page("views/leads_crm.py", title="Leads & CRM", icon="👥"),
            st.Page("views/followups.py", title="Follow-ups", icon="📬"),
        ],
        "Insights": [
            st.Page("views/dashboard.py", title="Dashboard", icon="📊"),
            st.Page("views/reports.py", title="Daily Reports", icon="📄"),
            st.Page("views/evals.py", title="AI Evals", icon="🧪"),
        ],
        "Control": [
            st.Page("views/demo_scenarios.py", title="Demo Scenarios", icon="🎬"),
            st.Page("views/admin.py", title="Admin", icon="⚙️"),
        ],
    }
)

theme.render_sidebar()
theme.render_global_banners()
pg.run()
