"""
Shared theme, CSS injection, sidebar status panel, and global alert banners
for the VoltRide AI Sales Agent.
"""

from __future__ import annotations

import streamlit as st

from core import config, db, followup

# Single commented CSS block — no external network calls
_GLOBAL_CSS = """
<style>
/* ---- Theme Tokens (works in both dark and light Streamlit themes) ---- */
:root {
    --vr-accent: #00C896;
    --vr-accent-soft: rgba(0, 200, 150, 0.14);
    --vr-surface: rgba(148, 163, 184, 0.08);
    --vr-surface-hover: rgba(148, 163, 184, 0.13);
    --vr-border: rgba(148, 163, 184, 0.20);
    --vr-shadow: 0 4px 18px rgba(0, 0, 0, 0.12);
    --vr-radius: 12px;
}

/* ---- Hide default Streamlit chrome while keeping sidebar toggle ---- */
#MainMenu { visibility: hidden; }
footer { visibility: hidden; }
[data-testid="stFooter"] { display: none; }

/* ---- Tighter top padding (clears fixed Streamlit header) & container spacing ---- */
[data-testid="stHeader"] {
    background: transparent !important;
}
.block-container {
    padding-top: 3.35rem !important;
    padding-bottom: 2.2rem !important;
    max-width: 1440px;
}

/* ---- Rounded Cards & Soft Shadows ---- */
.vr-card {
    background: var(--vr-surface);
    border: 1px solid var(--vr-border);
    border-radius: var(--vr-radius);
    padding: 1rem 1.15rem;
    box-shadow: var(--vr-shadow);
    margin-bottom: 0.85rem;
}

.vr-card-accent {
    border-left: 4px solid var(--vr-accent);
}

/* ---- Custom KPI Metric Cards ---- */
.vr-kpi-card {
    background: var(--vr-surface);
    border: 1px solid var(--vr-border);
    border-radius: var(--vr-radius);
    padding: 0.9rem 1.05rem;
    box-shadow: var(--vr-shadow);
    transition: border-color 0.15s ease, transform 0.15s ease;
    height: 100%;
}
.vr-kpi-card:hover {
    border-color: rgba(0, 200, 150, 0.55);
}
.vr-kpi-label {
    font-size: 0.78rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    opacity: 0.72;
    margin-bottom: 0.3rem;
}
.vr-kpi-value {
    font-size: 1.65rem;
    font-weight: 700;
    line-height: 1.15;
}
.vr-kpi-delta {
    font-size: 0.78rem;
    font-weight: 600;
    margin-top: 0.3rem;
    color: #00C896;
}
.vr-kpi-delta.neg {
    color: #EF4444;
}
.vr-kpi-delta.neutral {
    opacity: 0.72;
    color: inherit;
}

/* ---- Status Pills ---- */
.vr-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.2rem 0.62rem;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
    letter-spacing: 0.02em;
    border: 1px solid transparent;
    white-space: nowrap;
}
.vr-pill-grey   { background: rgba(148, 163, 184, 0.18); color: #CBD5E1; border-color: rgba(148, 163, 184, 0.35); }
.vr-pill-blue   { background: rgba(59, 130, 246, 0.18);  color: #60A5FA; border-color: rgba(59, 130, 246, 0.38); }
.vr-pill-purple { background: rgba(168, 85, 247, 0.18);  color: #C084FC; border-color: rgba(168, 85, 247, 0.38); }
.vr-pill-teal   { background: rgba(0, 200, 150, 0.18);   color: #2DD4BF; border-color: rgba(0, 200, 150, 0.40); }
.vr-pill-amber  { background: rgba(245, 158, 11, 0.18);  color: #FBBF24; border-color: rgba(245, 158, 11, 0.40); }
.vr-pill-green  { background: rgba(34, 197, 94, 0.18);   color: #4ADE80; border-color: rgba(34, 197, 94, 0.40); }
.vr-pill-red    { background: rgba(239, 68, 68, 0.18);   color: #F87171; border-color: rgba(239, 68, 68, 0.40); }

@media (prefers-color-scheme: light) {
    .vr-pill-grey   { color: #475569; }
    .vr-pill-blue   { color: #1D4ED8; }
    .vr-pill-purple { color: #7E22CE; }
    .vr-pill-teal   { color: #0F766E; }
    .vr-pill-amber  { color: #B45309; }
    .vr-pill-green  { color: #15803D; }
    .vr-pill-red    { color: #B91C1C; }
}

/* ---- Score Bar ---- */
.vr-score-wrap {
    width: 100%;
    min-width: 110px;
}
.vr-score-track {
    width: 100%;
    height: 8px;
    border-radius: 999px;
    background: rgba(148, 163, 184, 0.22);
    overflow: hidden;
}
.vr-score-fill {
    height: 100%;
    border-radius: 999px;
    transition: width 0.25s ease;
}

/* ---- Tool Call Chip ---- */
.vr-tool-chip {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.28rem 0.65rem;
    border-radius: 8px;
    font-size: 0.78rem;
    font-weight: 600;
    background: rgba(0, 200, 150, 0.10);
    border: 1px solid rgba(0, 200, 150, 0.30);
    margin: 0.15rem 0.25rem 0.15rem 0;
}

/* ---- Section Header ---- */
.vr-section-header {
    margin-bottom: 0.9rem;
}
.vr-section-title {
    font-size: 1.45rem;
    font-weight: 700;
    line-height: 1.25;
    margin: 0;
}
.vr-section-sub {
    font-size: 0.9rem;
    opacity: 0.75;
    margin-top: 0.2rem;
}

/* ---- Styled Buttons ---- */
div.stButton > button,
div.stDownloadButton > button {
    border-radius: 10px !important;
    font-weight: 600 !important;
    transition: transform 0.12s ease, box-shadow 0.12s ease !important;
}
div.stButton > button:hover,
div.stDownloadButton > button:hover {
    transform: translateY(-1px);
}

/* ---- Chat Bubbles ---- */
[data-testid="stChatMessage"] {
    border-radius: 12px !important;
    border: 1px solid var(--vr-border);
    background: var(--vr-surface);
    padding: 0.75rem 0.95rem !important;
    margin-bottom: 0.55rem !important;
}

/* ---- Outbound Preview Bubble ---- */
.vr-outbound-bubble {
    background: rgba(0, 200, 150, 0.10);
    border: 1px solid rgba(0, 200, 150, 0.32);
    border-radius: 12px 12px 2px 12px;
    padding: 0.75rem 0.95rem;
    font-size: 0.9rem;
    margin-top: 0.45rem;
}

/* ---- Timeline ---- */
.vr-timeline-item {
    border-left: 2px solid var(--vr-accent);
    padding: 0.35rem 0 0.75rem 0.9rem;
    margin-left: 0.4rem;
    position: relative;
}
.vr-timeline-item::before {
    content: "";
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--vr-accent);
    position: absolute;
    left: -6px;
    top: 0.55rem;
}

/* ---- Sidebar Brand & Status ---- */
.vr-sidebar-brand {
    padding: 0.25rem 0 0.75rem 0;
    border-bottom: 1px solid var(--vr-border);
    margin-bottom: 0.75rem;
}
.vr-sidebar-logo {
    font-size: 1.25rem;
    font-weight: 800;
    letter-spacing: -0.02em;
}
.vr-sidebar-tag {
    font-size: 0.76rem;
    opacity: 0.7;
}
.vr-status-panel {
    background: var(--vr-surface);
    border: 1px solid var(--vr-border);
    border-radius: 12px;
    padding: 0.75rem 0.85rem;
    font-size: 0.8rem;
}
.vr-status-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0.22rem 0;
    gap: 0.4rem;
}
.vr-dot {
    display: inline-block;
    width: 9px;
    height: 9px;
    border-radius: 50%;
    margin-right: 0.35rem;
}
.vr-dot-green { background: #22C55E; box-shadow: 0 0 8px rgba(34, 197, 94, 0.7); }
.vr-dot-amber { background: #F59E0B; box-shadow: 0 0 8px rgba(245, 158, 11, 0.7); }
.vr-dot-red   { background: #EF4444; box-shadow: 0 0 8px rgba(239, 68, 68, 0.7); }

/* ---- Global Alert Banner ---- */
.vr-alert-banner {
    background: rgba(239, 68, 68, 0.16);
    border: 1px solid rgba(239, 68, 68, 0.45);
    border-radius: 10px;
    padding: 0.65rem 1rem;
    margin-bottom: 0.9rem;
    font-weight: 600;
    font-size: 0.88rem;
}

/* ---- Mobile / Narrow Viewport Adjustments ---- */
@media (max-width: 768px) {
    .block-container {
        padding-left: 0.75rem !important;
        padding-right: 0.75rem !important;
    }
    .vr-kpi-value {
        font-size: 1.35rem;
    }
}
</style>
"""


def apply_theme() -> None:
    """Inject the single shared CSS stylesheet for VoltRide UI."""
    st.markdown(_GLOBAL_CSS, unsafe_allow_html=True)


def _compute_health_status() -> tuple[str, str, str]:
    """Return (dot_class, label, active_llm_label) from recent llm_calls and flags."""
    sim_all = db.get_flag("SIMULATE_ALL_FAILURE", default=False)
    sim_primary = db.get_flag("SIMULATE_PRIMARY_FAILURE", default=False)
    recent_calls = db.list_llm_calls(limit=10)

    active_llm = (
        f"Fallback ({config.LLM_FALLBACK_MODEL.split('/')[-1]})"
        if sim_primary
        else f"Primary ({config.LLM_PRIMARY_MODEL.split('/')[-1]})"
    )

    if sim_all:
        return "vr-dot-red", "Outage (Sim All Fail)", "Disabled (Sim)"

    if not recent_calls:
        has_key = bool(config.OPENROUTER_API_KEY or config.GOOGLE_API_KEY or config.GROQ_API_KEY)
        return ("vr-dot-green", "Ready", active_llm) if has_key else ("vr-dot-amber", "No API Key", active_llm)

    err_count = sum(1 for c in recent_calls if not c.get("success", True))
    if err_count == 0 and not sim_primary:
        return "vr-dot-green", "Healthy", active_llm
    if err_count >= max(1, len(recent_calls) // 2) or sim_primary:
        if err_count == len(recent_calls):
            return "vr-dot-red", "Degraded (Errors)", active_llm
        return "vr-dot-amber", "Degraded / Fallback", active_llm
    return "vr-dot-amber", f"{err_count} recent err", active_llm


def render_sidebar() -> None:
    """Render the VoltRide AI sidebar header and live system status panel."""
    with st.sidebar:
        st.markdown(
            """
            <div class="vr-sidebar-brand">
                <div class="vr-sidebar-logo">⚡ VoltRide AI</div>
                <div class="vr-sidebar-tag">Consultative EV Sales Operations</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        dot_cls, health_label, active_llm = _compute_health_status()
        sim_now = followup.get_simulated_now().strftime("%b %d, %H:%M")

        all_fus = db.list_followups()
        awaiting_fu = sum(1 for f in all_fus if f.get("status") == "pending")
        open_escs = sum(1 for e in db.list_escalations() if e.get("status") == "open")

        st.markdown(
            f"""
            <div class="vr-status-panel">
                <div class="vr-status-row">
                    <span><strong>System</strong></span>
                    <span><span class="vr-dot {dot_cls}"></span>{health_label}</span>
                </div>
                <div class="vr-status-row">
                    <span><strong>Active LLM</strong></span>
                    <span style="text-align:right;">{active_llm}</span>
                </div>
                <div class="vr-status-row">
                    <span><strong>Sim Clock</strong></span>
                    <span>{sim_now}</span>
                </div>
                <div class="vr-status-row">
                    <span><strong>Pending Follow-ups</strong></span>
                    <span>{awaiting_fu}</span>
                </div>
                <div class="vr-status-row">
                    <span><strong>Open Escalations</strong></span>
                    <span>{open_escs}</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_global_banners() -> None:
    """Display a visible red banner across all pages if any failure simulation is active."""
    sim_all = db.get_flag("SIMULATE_ALL_FAILURE", default=False)
    sim_primary = db.get_flag("SIMULATE_PRIMARY_FAILURE", default=False)
    if sim_all:
        st.markdown(
            '<div class="vr-alert-banner">🚨 ADMIN FAILURE MODE ACTIVE: All LLM models are simulated as failing. '
            "Conversations will gracefully escalate to human specialists. (Turn off in Control → Admin)</div>",
            unsafe_allow_html=True,
        )
    elif sim_primary:
        st.markdown(
            '<div class="vr-alert-banner">⚠️ ADMIN FAILURE MODE ACTIVE: Primary LLM failure is simulated. '
            f"Requests are automatically routing to fallback model ({config.LLM_FALLBACK_MODEL}). (Turn off in Control → Admin)</div>",
            unsafe_allow_html=True,
        )
