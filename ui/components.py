"""
Reusable UI components for VoltRide AI Sales Agent.
Every page imports these primitives for consistent SaaS styling.
"""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

_PILL_COLOR_MAP: dict[str, str] = {
    # Lead stages
    "new": "grey",
    "engaged": "blue",
    "qualified": "purple",
    "test_ride_booked": "teal",
    "negotiation": "amber",
    "converted": "green",
    "lost": "red",
    # Sentiment
    "positive": "green",
    "neutral": "grey",
    "hesitant": "amber",
    "negative": "red",
    "frustrated": "red",
    # Priority / status
    "high": "red",
    "medium": "amber",
    "low": "grey",
    "active": "teal",
    "open": "red",
    "resolved": "green",
    "sent": "green",
    "pending": "blue",
    "skipped": "amber",
    "opted_out": "red",
    "needs_human_followup": "amber",
    # Explicit color names
    "grey": "grey",
    "blue": "blue",
    "purple": "purple",
    "teal": "teal",
    "amber": "amber",
    "green": "green",
    "red": "red",
}

CHANNEL_ICONS: dict[str, str] = {
    "whatsapp": "💬 WhatsApp",
    "sms": "📱 SMS",
    "email": "✉️ Email",
}


def pill_html(text: str, kind: str = "grey") -> str:
    """Return HTML for a colored status pill."""
    color = _PILL_COLOR_MAP.get(str(kind).lower(), "grey")
    safe_text = html.escape(str(text))
    return f'<span class="vr-pill vr-pill-{color}">{safe_text}</span>'


def status_pill(text: str, kind: str = "grey") -> None:
    """Render a colored status pill for stage, sentiment, or priority."""
    st.markdown(pill_html(text, kind), unsafe_allow_html=True)


def kpi_card(
    label: str,
    value: Any,
    delta: str | None = None,
    help: str | None = None,
) -> None:
    """Render a styled KPI metric card."""
    safe_label = html.escape(str(label))
    safe_val = html.escape(str(value))
    title_attr = f' title="{html.escape(help)}"' if help else ""
    delta_html = ""
    if delta is not None and str(delta).strip() != "":
        d_str = str(delta).strip()
        cls = "neg" if d_str.startswith("-") else ("neutral" if d_str.startswith("•") else "")
        delta_html = f'<div class="vr-kpi-delta {cls}">{html.escape(d_str)}</div>'

    st.markdown(
        f"""
        <div class="vr-kpi-card"{title_attr}>
            <div class="vr-kpi-label">{safe_label}</div>
            <div class="vr-kpi-value">{safe_val}</div>
            {delta_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def score_bar_html(score_0_to_100: int | float, delta: int | float | None = None) -> str:
    """Return HTML for a 0-100 lead score progress bar with optional change arrow."""
    score = max(0, min(100, int(score_0_to_100 or 0)))
    if score >= 75:
        color = "#22C55E"
    elif score >= 50:
        color = "#00C896"
    elif score >= 30:
        color = "#F59E0B"
    else:
        color = "#EF4444"

    delta_tag = ""
    if delta is not None and delta != 0:
        arrow = "▲" if delta > 0 else "▼"
        d_color = "#22C55E" if delta > 0 else "#EF4444"
        delta_tag = f' <span style="color:{d_color};font-weight:700;">{arrow} {abs(int(delta))}</span>'

    return f"""
    <div class="vr-score-wrap">
        <div style="display:flex;justify-content:space-between;font-size:0.78rem;margin-bottom:3px;">
            <span><strong>Score</strong></span>
            <span><strong>{score}/100</strong>{delta_tag}</span>
        </div>
        <div class="vr-score-track">
            <div class="vr-score-fill" style="width:{score}%;background:{color};"></div>
        </div>
    </div>
    """


def score_bar(score_0_to_100: int | float, delta: int | float | None = None) -> None:
    """Render a 0-100 lead score bar."""
    st.markdown(score_bar_html(score_0_to_100, delta=delta), unsafe_allow_html=True)


def lead_header(lead: dict[str, Any]) -> None:
    """Render a compact lead summary header with stage pill, score bar, consent & opt-out badges."""
    name = html.escape(str(lead.get("name", "Unknown Lead")))
    city = html.escape(str(lead.get("city") or "N/A"))
    source = html.escape(str(lead.get("source") or "direct"))
    stage = str(lead.get("stage") or "new")
    score = int(lead.get("score") or 0)
    consent = bool(lead.get("consent"))
    opted_out = bool(lead.get("opted_out"))

    badges = [pill_html(stage.replace("_", " ").title(), stage)]
    if opted_out:
        badges.append(pill_html("Opted out", "red"))
    elif consent:
        badges.append(pill_html("Consent ✓", "green"))
    else:
        badges.append(pill_html("No Consent", "amber"))

    c_info, c_score = st.columns([2.4, 1.1])
    with c_info:
        st.markdown(
            f"""
            <div class="vr-card vr-card-accent" style="margin-bottom:0.5rem;">
                <div style="display:flex;flex-wrap:wrap;align-items:center;gap:0.5rem;justify-content:space-between;">
                    <div>
                        <div style="font-size:1.15rem;font-weight:700;">{name}</div>
                        <div style="font-size:0.82rem;opacity:0.75;">📍 {city} &nbsp;•&nbsp; Source: {source}</div>
                    </div>
                    <div style="display:flex;flex-wrap:wrap;gap:0.35rem;">
                        {"".join(badges)}
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c_score:
        st.markdown(
            f'<div class="vr-card" style="margin-bottom:0.5rem;">{score_bar_html(score)}</div>',
            unsafe_allow_html=True,
        )


def tool_call_chip(tool_name: str, args: Any = None, result_status: str = "ok") -> None:
    """Render a compact tool call chip."""
    icon = "✓" if str(result_status).lower() in {"ok", "success", "true"} else "⚠"
    safe_name = html.escape(str(tool_name))
    arg_preview = ""
    if isinstance(args, dict) and args:
        pairs = [f"{k}={v}" for k, v in list(args.items())[:2]]
        arg_preview = f" ({html.escape(', '.join(pairs))})"
    st.markdown(
        f'<span class="vr-tool-chip">🔧 <code>{safe_name}</code>{arg_preview} <span>{icon}</span></span>',
        unsafe_allow_html=True,
    )


def empty_state(icon: str, title: str, hint: str) -> None:
    """Render a centered empty-state card."""
    st.markdown(
        f"""
        <div class="vr-card" style="text-align:center;padding:2rem 1.25rem;">
            <div style="font-size:2rem;margin-bottom:0.4rem;">{html.escape(icon)}</div>
            <div style="font-size:1.05rem;font-weight:700;margin-bottom:0.25rem;">{html.escape(title)}</div>
            <div style="font-size:0.88rem;opacity:0.75;">{html.escape(hint)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def section_header(title: str, subtitle: str | None = None) -> None:
    """Render a consistent page/section header."""
    sub_html = f'<div class="vr-section-sub">{html.escape(subtitle)}</div>' if subtitle else ""
    st.markdown(
        f"""
        <div class="vr-section-header">
            <div class="vr-section-title">{html.escape(title)}</div>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )
