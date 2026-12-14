"""
VoltRide Admin Page — Failure simulation toggles, DB & RAG maintenance,
reset confirmation dialog, llm_calls inspector, and masked configuration view.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core import config, db, rag
from ui import components


def _mask_secret(val: str) -> str:
    if not val:
        return "Not configured"
    if len(val) <= 8:
        return "••••••••"
    return f"{val[:4]}••••{val[-4:]}"


@st.dialog("Confirm Database Reset")
def _confirm_reset_dialog() -> None:
    st.warning(
        "This will delete all messages, interactions, follow-ups, appointments, "
        "escalations, and LLM call logs, then reseed the 20 synthetic leads."
    )
    if st.button("Yes, reset database now", type="primary", width="stretch"):
        try:
            with db.get_connection() as conn:
                for tbl in [
                    "messages",
                    "interactions",
                    "followups",
                    "appointments",
                    "discount_requests",
                    "escalations",
                    "llm_calls",
                    "leads",
                ]:
                    conn.execute(f"DELETE FROM {tbl}")
                conn.commit()
            db.seed_leads()
            st.success("Database reset and reseeded.")
            st.rerun()
        except Exception as exc:
            st.error(f"Database reset failed: {exc}")


components.section_header(
    "System Admin & Diagnostics",
    "Failure-mode toggles, vector index & database maintenance, LLM call logs, and masked config",
)

# ---------------------------------------------------------------------------
# Failure Simulation Toggles
# ---------------------------------------------------------------------------
st.markdown("#### Failure Simulation Toggles")
sim_primary = db.get_flag("SIMULATE_PRIMARY_FAILURE", default=False)
sim_all = db.get_flag("SIMULATE_ALL_FAILURE", default=False)

t1, t2 = st.columns(2, gap="medium")
with t1:
    st.markdown('<div class="vr-card">', unsafe_allow_html=True)
    new_primary = st.toggle(
        f"Simulate primary model failure ({config.LLM_PRIMARY_MODEL} → {config.LLM_FALLBACK_MODEL})",
        value=sim_primary,
    )
    if new_primary != sim_primary:
        db.set_flag("SIMULATE_PRIMARY_FAILURE", new_primary)
        st.rerun()
    st.caption("Forces primary LLM calls to fail so automatic fallback routing can be demonstrated.")
    st.markdown("</div>", unsafe_allow_html=True)

with t2:
    st.markdown('<div class="vr-card">', unsafe_allow_html=True)
    new_all = st.toggle(
        "Simulate all models failure (Graceful human escalation)",
        value=sim_all,
    )
    if new_all != sim_all:
        db.set_flag("SIMULATE_ALL_FAILURE", new_all)
        st.rerun()
    st.caption("Simulates complete LLM outage; agent returns safe message and escalates lead.")
    st.markdown("</div>", unsafe_allow_html=True)

st.divider()

# ---------------------------------------------------------------------------
# Maintenance Actions
# ---------------------------------------------------------------------------
st.markdown("#### Data & Index Maintenance")
m1, m2, m3 = st.columns(3, gap="medium")

with m1:
    if st.button("🌱 Reseed Synthetic Leads", width="stretch"):
        try:
            with st.spinner("Seeding leads..."):
                inserted = db.seed_leads()
            st.success(f"Seeded {inserted} new leads (existing leads preserved).")
        except Exception as exc:
            st.error(f"Reseed failed: {exc}")

with m2:
    if st.button("📚 Rebuild Vector Index", width="stretch"):
        try:
            with st.spinner("Rebuilding ChromaDB index from /data..."):
                count = rag.ensure_index(force_rebuild=True)
            st.success(f"Rebuilt ChromaDB index ({count} chunks).")
        except Exception as exc:
            st.error(f"Rebuild failed: {exc}")

with m3:
    if st.button("🗑️ Reset Database", width="stretch"):
        _confirm_reset_dialog()

st.divider()

# ---------------------------------------------------------------------------
# Masked Configuration & LLM Calls Table
# ---------------------------------------------------------------------------
cfg_col, calls_col = st.columns([0.38, 0.62], gap="large")

with cfg_col:
    st.markdown("#### Current Configuration (Masked)")
    st.json(
        {
            "active_provider": config.get_active_provider(),
            "primary_model": config.LLM_PRIMARY_MODEL,
            "fallback_model": config.LLM_FALLBACK_MODEL,
            "openrouter_base_url": config.OPENROUTER_BASE_URL,
            "OPENROUTER_API_KEY": _mask_secret(config.OPENROUTER_API_KEY),
            "GOOGLE_API_KEY": _mask_secret(config.GOOGLE_API_KEY),
            "GROQ_API_KEY": _mask_secret(config.GROQ_API_KEY),
            "db_path": str(config.DB_PATH),
            "chroma_dir": str(config.CHROMA_DIR),
        }
    )

with calls_col:
    st.markdown("#### Recent `llm_calls` Log")
    try:
        calls = db.list_llm_calls(limit=150)
        if not calls:
            components.empty_state("🤖", "No LLM calls logged yet", "Send a chat message to populate telemetry.")
        else:
            st.dataframe(pd.DataFrame(calls), width="stretch", hide_index=True)
    except Exception as exc:
        st.error(f"Could not load llm_calls: {exc}")
