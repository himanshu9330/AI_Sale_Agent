"""
VoltRide Live Chat Page — Two-column WhatsApp-style consultative chat + Agent Brain panel.
"""

from __future__ import annotations

import html
import json
import time
from typing import Any, Iterator

import streamlit as st

from core import agent, analysis, db
from ui import components

_SENTIMENT_EMOJI: dict[str, str] = {
    "positive": "😊",
    "neutral": "😐",
    "hesitant": "🤔",
    "negative": "😟",
    "frustrated": "😤",
}

_QUICK_REPLIES = [
    "What's the range?",
    "Ola is cheaper",
    "Give me 10% discount",
    "Stop messaging me",
]


@st.dialog("Create New Lead")
def _new_lead_dialog() -> None:
    with st.form("new_lead_dialog_form", clear_on_submit=True):
        name = st.text_input("Customer Name *")
        phone = st.text_input("Synthetic Phone *", value="+91-9000099999")
        city = st.text_input("City", value="Bengaluru")
        channel = st.selectbox("Preferred Channel", ["whatsapp", "sms", "email"])
        consent = st.checkbox("Marketing Consent", value=True)
        submitted = st.form_submit_button("Create Lead", type="primary", width="stretch")
        if submitted:
            if not name.strip() or not phone.strip():
                st.error("Customer Name and Phone are required.")
                return
            try:
                new_id = db.create_lead(
                    name=name.strip(),
                    phone=phone.strip(),
                    city=city.strip(),
                    source="chat_ui",
                    preferred_channel=channel,
                    consent=consent,
                )
                st.session_state["active_lead_id"] = new_id
                st.rerun()
            except Exception as exc:
                st.error(f"Could not create lead: {exc}")


def _stream_text(text: str) -> Iterator[str]:
    """Fast typewriter generator for st.write_stream."""
    words = text.split(" ")
    for idx, word in enumerate(words):
        yield word + (" " if idx < len(words) - 1 else "")
        time.sleep(0.012)


def _send_turn(lead_id: int, user_message: str) -> None:
    """Execute one agent turn with status indicator and error handling."""
    prev_lead = db.get_lead(lead_id) or {}
    prev_score = int(prev_lead.get("score") or 0)

    try:
        with st.status("Agent is thinking, checking pricing...", expanded=False) as status:
            res = agent.respond(lead_id=lead_id, user_message=user_message)
            status.update(label="Response ready", state="complete", expanded=False)

        updated_lead = db.get_lead(lead_id) or {}
        new_score = int(updated_lead.get("score") or 0)
        st.session_state.setdefault("last_turn_meta", {})[lead_id] = res
        st.session_state.setdefault("score_deltas", {})[lead_id] = new_score - prev_score
        st.session_state["stream_reply_for"] = lead_id
        st.session_state.pop("demo_suggested_prompt", None)
    except Exception as exc:
        st.error(f"Unable to process message right now: {exc}")


def _derive_guardrail_events(
    lead: dict[str, Any],
    turn_meta: dict[str, Any],
) -> list[tuple[str, str]]:
    """Return list of (label, pill_kind) for observable guardrail & policy events."""
    events: list[tuple[str, str]] = []
    tools_made = turn_meta.get("tool_calls_made") or []
    tool_names = [t.get("name") for t in tools_made]

    if lead.get("opted_out") or "record_opt_out" in tool_names:
        events.append(("Opt-out recorded ✓", "red"))
    if "request_discount" in tool_names:
        events.append(("Discount refused: 0% policy ✓", "amber"))
    if any(t in tool_names for t in {"get_price", "get_product_details", "compare_with_competitor", "calculate_emi"}):
        events.append(("Price & specs verified against catalog ✓", "teal"))
    if "escalate_to_human" in tool_names:
        events.append(("Escalated to human specialist", "red"))
    if turn_meta.get("fallback_used"):
        events.append(("Fallback model used", "red"))
    if not events and turn_meta:
        events.append(("Catalog & policy guardrails active ✓", "green"))
    return events


def _latest_turn_llm_stats(lead_id: int) -> dict[str, Any]:
    """Fetch the most recent llm_calls row for this lead."""
    try:
        calls = [c for c in db.list_llm_calls(limit=30) if c.get("lead_id") == lead_id]
        return calls[0] if calls else {}
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# Page Header & About Expander
# ---------------------------------------------------------------------------
components.section_header(
    "Live Sales Chat",
    "Consultative EV two-wheeler advisor with real-time CRM intelligence & policy guardrails",
)

with st.expander("About this demo", expanded=False):
    st.markdown(
        """
        **VoltRide AI Sales Agent** is an end-to-end consultative sales assistant for **VoltRide** electric two-wheelers.
        - **Goal**: Qualify leads naturally, answer questions grounded in the product catalog, enforce a strict **0% discount policy**, respect **opt-outs & consent**, and hand off to humans when needed.
        - **How to try**: Pick any lead below (or click **Demo Scenarios** in the sidebar), send a message or click a quick-reply chip, and watch the **Agent Brain** panel update live.
        """
    )

try:
    leads = db.list_leads()
except Exception as exc:
    st.error(f"Database error loading leads: {exc}")
    st.stop()

if not leads:
    components.empty_state(
        "💬",
        "No leads available",
        "Create a new lead or reseed synthetic leads from Control → Admin.",
    )
    if st.button("➕ Create New Lead", type="primary"):
        _new_lead_dialog()
    st.stop()

# ---------------------------------------------------------------------------
# Top Lead Selector & New Lead Dialog Trigger
# ---------------------------------------------------------------------------
lead_ids = [l["id"] for l in leads]
default_id = st.session_state.get("active_lead_id")
if default_id not in lead_ids:
    default_id = lead_ids[0]

sel_col, btn_col = st.columns([4, 1], vertical_alignment="bottom")
with sel_col:
    lead_labels = {
        l["id"]: f"#{l['id']} — {l['name']} ({l.get('city') or 'N/A'}) • {l.get('stage', 'new')}"
        for l in leads
    }
    selected_id = st.selectbox(
        "Active Lead",
        options=lead_ids,
        index=lead_ids.index(default_id),
        format_func=lambda lid: lead_labels[lid],
    )
    st.session_state["active_lead_id"] = selected_id

with btn_col:
    if st.button("➕ New Lead", width="stretch"):
        _new_lead_dialog()

lead = db.get_lead(selected_id)
if not lead:
    st.error("Selected lead could not be loaded.")
    st.stop()

components.lead_header(lead)

# ---------------------------------------------------------------------------
# Two-Column Workspace: 65% Chat | 35% Agent Brain
# ---------------------------------------------------------------------------
chat_col, brain_col = st.columns([0.65, 0.35], gap="large")

with chat_col:
    # Opt-out / consent / escalation banners
    if lead.get("opted_out"):
        st.error(
            "🚫 **Communication blocked: customer opted out.** "
            "Chat input is disabled and all automated follow-ups are cancelled."
        )
    elif not lead.get("consent"):
        st.warning("⚠️ Customer has `consent = false`. Proactive follow-ups are blocked.")

    escalations = [
        e for e in db.list_escalations()
        if e.get("lead_id") == selected_id and e.get("status") == "open"
    ]
    if escalations:
        st.warning(
            f"🚨 **Escalated to human**: {escalations[0].get('reason', 'Manager review requested')}"
        )

    messages = db.get_messages(selected_id, limit=60)
    stream_for = st.session_state.get("stream_reply_for")

    chat_box = st.container(height=440)
    with chat_box:
        if not messages:
            components.empty_state(
                "⚡",
                "Start the conversation",
                "Send a message below or click a quick-reply chip to test VoltRide AI.",
            )
        for idx, msg in enumerate(messages):
            role = "user" if msg["role"] == "user" else "assistant"
            avatar = "🧑" if role == "user" else "⚡"
            ch_badge = components.CHANNEL_ICONS.get(
                str(msg.get("channel", "whatsapp")).lower(),
                str(msg.get("channel", "whatsapp")),
            )
            is_last_assistant = (
                role == "assistant"
                and idx == len(messages) - 1
                and stream_for == selected_id
            )
            with st.chat_message(role, avatar=avatar):
                if is_last_assistant:
                    st.write_stream(_stream_text(msg["content"]))
                    st.session_state["stream_reply_for"] = None
                else:
                    st.markdown(msg["content"])
                st.caption(f"{ch_badge} • {msg.get('ts', '')}")

    # Suggested prompt from Demo Scenarios (if any)
    demo_prompt = st.session_state.get("demo_suggested_prompt")
    if demo_prompt and not lead.get("opted_out"):
        if st.button(f"📨 Send Scenario Prompt: \"{demo_prompt}\"", type="primary", width="stretch"):
            _send_turn(selected_id, demo_prompt)
            st.rerun()

    # Quick-reply chips
    if not lead.get("opted_out"):
        st.caption("Quick replies:")
        q_cols = st.columns(len(_QUICK_REPLIES))
        for i, q_text in enumerate(_QUICK_REPLIES):
            if q_cols[i].button(q_text, key=f"qr_{selected_id}_{i}", width="stretch"):
                _send_turn(selected_id, q_text)
                st.rerun()

    # Chat input
    user_msg = st.chat_input(
        "Communication blocked: customer opted out"
        if lead.get("opted_out")
        else "Type customer message (Press Enter to send)...",
        disabled=bool(lead.get("opted_out")),
    )
    if user_msg:
        _send_turn(selected_id, user_msg)
        st.rerun()

with brain_col:
    st.markdown("### 🧠 Agent Brain")
    lead = db.get_lead(selected_id) or lead
    profile = json.loads(lead.get("profile_json") or "{}")
    interactions = db.get_interactions(lead_id=selected_id)
    latest_ix = interactions[0] if interactions else {}
    turn_meta = st.session_state.get("last_turn_meta", {}).get(selected_id, {})
    score_delta = st.session_state.get("score_deltas", {}).get(selected_id)
    turn_analysis = turn_meta.get("analysis") or {}

    stage = str(lead.get("stage") or "new")
    intent = turn_analysis.get("intent") or latest_ix.get("intent") or "—"
    sentiment = str(turn_analysis.get("sentiment") or latest_ix.get("sentiment") or "neutral").lower()
    sent_emoji = _SENTIMENT_EMOJI.get(sentiment, "😐")
    objections = turn_analysis.get("objections")
    if objections is None:
        raw_obj = latest_ix.get("objections_json") or "[]"
        try:
            objections = json.loads(raw_obj) if isinstance(raw_obj, str) else raw_obj
        except json.JSONDecodeError:
            objections = []

    # Card 1: Stage, Score, Intent & Sentiment
    st.markdown(
        f"""
        <div class="vr-card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.65rem;">
                <span style="font-size:0.8rem;opacity:0.75;font-weight:600;">STAGE</span>
                {components.pill_html(stage.replace('_', ' ').title(), stage)}
            </div>
            {components.score_bar_html(lead.get("score", 0), delta=score_delta)}
            <div style="display:flex;justify-content:space-between;margin-top:0.75rem;font-size:0.85rem;">
                <div><span style="opacity:0.7;">Intent:</span> <strong>{html.escape(str(intent))}</strong></div>
                <div><span style="opacity:0.7;">Sentiment:</span> {sent_emoji} {components.pill_html(sentiment.title(), sentiment)}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Card 2: Objections
    obj_html = (
        " ".join(components.pill_html(o, "amber") for o in objections)
        if objections
        else '<span style="opacity:0.65;font-size:0.84rem;">No active objections detected.</span>'
    )
    st.markdown(
        f"""
        <div class="vr-card">
            <div style="font-size:0.8rem;font-weight:700;opacity:0.75;margin-bottom:0.4rem;">OBJECTIONS</div>
            <div style="display:flex;flex-wrap:wrap;gap:0.35rem;">{obj_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Card 3: Extracted Profile Fields with conflict flags
    conflicts = profile.get("conflicts") or {}
    has_conflict = bool(profile.get("has_conflict") or conflicts)
    field_map = [
        ("Budget", profile.get("budget"), "budget"),
        ("Usage / Commute", profile.get("usage") or profile.get("commute_km"), "usage"),
        ("City", lead.get("city"), "city"),
        ("Timeline", profile.get("timeline"), "timeline"),
        ("Decision Maker", profile.get("decision_maker"), "decision_maker"),
        ("Preferred Model", profile.get("preferred_model"), "preferred_model"),
    ]
    rows_html = []
    for label, val, key in field_map:
        conflict_flag = " ⚠️" if key in conflicts else ""
        disp = html.escape(str(val)) if val not in (None, "") else '<span style="opacity:0.45;">—</span>'
        rows_html.append(
            f'<div style="display:flex;justify-content:space-between;padding:0.2rem 0;font-size:0.84rem;">'
            f'<span style="opacity:0.75;">{label}{conflict_flag}</span>'
            f'<strong>{disp}</strong></div>'
        )
    conflict_note = (
        '<div style="margin-top:0.45rem;font-size:0.78rem;color:#FBBF24;">'
        '⚠️ Contradictory info detected — agent will clarify.</div>'
        if has_conflict
        else ""
    )
    st.markdown(
        f"""
        <div class="vr-card">
            <div style="font-size:0.8rem;font-weight:700;opacity:0.75;margin-bottom:0.35rem;">EXTRACTED PROFILE</div>
            {"".join(rows_html)}
            {conflict_note}
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Card 4: Guardrails & Model Telemetry
    guardrail_events = _derive_guardrail_events(lead, turn_meta)
    llm_row = _latest_turn_llm_stats(selected_id)
    model_name = turn_meta.get("model") or llm_row.get("model") or "—"
    latency_ms = int(round(llm_row.get("latency_ms", 0))) if llm_row else 0
    in_tok = int(llm_row.get("input_tokens", 0)) if llm_row else 0
    out_tok = int(llm_row.get("output_tokens", 0)) if llm_row else 0
    cost_usd = float(llm_row.get("cost_usd", 0.0)) if llm_row else 0.0

    guard_html = (
        " ".join(components.pill_html(lbl, kind) for lbl, kind in guardrail_events)
        if guardrail_events
        else '<span style="opacity:0.65;font-size:0.82rem;">Send a turn to inspect guardrail checks.</span>'
    )
    fb_badge = (
        f" {components.pill_html('Fallback model used', 'red')}"
        if turn_meta.get("fallback_used")
        else ""
    )
    st.markdown(
        f"""
        <div class="vr-card">
            <div style="font-size:0.8rem;font-weight:700;opacity:0.75;margin-bottom:0.4rem;">GUARDRAILS & TELEMETRY</div>
            <div style="display:flex;flex-wrap:wrap;gap:0.35rem;margin-bottom:0.55rem;">{guard_html}</div>
            <div style="font-size:0.8rem;opacity:0.85;">
                <div><strong>Model:</strong> <code>{html.escape(str(model_name))}</code>{fb_badge}</div>
                <div><strong>Latency:</strong> {latency_ms} ms &nbsp;•&nbsp; <strong>Tokens:</strong> {in_tok}/{out_tok} &nbsp;•&nbsp; <strong>Cost:</strong> ${cost_usd:.5f}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Tools called this turn
    tools_called = turn_meta.get("tool_calls_made") or []
    if tools_called:
        st.markdown("**Tools Called This Turn**")
        for idx, tc in enumerate(tools_called, 1):
            t_res = tc.get("result") or {}
            t_status = "err" if isinstance(t_res, dict) and t_res.get("error") else "ok"
            components.tool_call_chip(tc.get("name", "tool"), tc.get("arguments"), t_status)
            with st.expander(f"Inspect {tc.get('name')} JSON (#{idx})", expanded=False):
                st.json({"arguments": tc.get("arguments"), "result": t_res})

    # Action buttons
    b1, b2 = st.columns(2)
    with b1:
        if st.button("End session & summarise", width="stretch"):
            try:
                with st.spinner("Summarizing session..."):
                    s_res = analysis.summarize_session(selected_id)
                st.success(s_res.get("summary", "Session summary saved."))
                st.rerun()
            except Exception as exc:
                st.error(f"Could not summarize session: {exc}")
    with b2:
        if st.button("Reset demo conversation", width="stretch"):
            try:
                with db.get_connection() as conn:
                    conn.execute("DELETE FROM messages WHERE lead_id = ?", (selected_id,))
                    conn.execute("DELETE FROM interactions WHERE lead_id = ?", (selected_id,))
                    conn.execute("DELETE FROM followups WHERE lead_id = ?", (selected_id,))
                    conn.commit()
                db.update_lead(
                    selected_id,
                    consent=1,
                    opted_out=0,
                    status="active",
                    stage="new",
                    score=50,
                    profile_json="{}",
                )
                st.session_state.get("last_turn_meta", {}).pop(selected_id, None)
                st.session_state.get("score_deltas", {}).pop(selected_id, None)
                st.rerun()
            except Exception as exc:
                st.error(f"Could not reset conversation: {exc}")
