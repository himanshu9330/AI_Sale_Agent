"""
VoltRide Leads & CRM Page — Pipeline table, multi-filter search, lead detail tabs, and actions.
"""

from __future__ import annotations

import html
import json

import pandas as pd
import streamlit as st

from core import db
from ui import components

_STAGE_EMOJI: dict[str, str] = {
    "new": "⚪",
    "engaged": "🔵",
    "qualified": "🟣",
    "test_ride_booked": "🩵",
    "negotiation": "🟠",
    "converted": "🟢",
    "lost": "🔴",
}

_LOST_REASONS = [
    "budget_mismatch",
    "chose_competitor",
    "no_response",
    "not_buying_now",
    "opted_out",
    "other",
]

components.section_header(
    "Leads & CRM",
    "Searchable lead pipeline, full conversation transcripts, follow-up timelines, and CRM actions",
)

try:
    leads = db.list_leads()
    appointments = db.list_appointments()
except Exception as exc:
    st.error(f"Unable to load CRM data: {exc}")
    st.stop()

if not leads:
    components.empty_state(
        "👥",
        "No leads in CRM",
        "Create a lead in Live Chat or reseed synthetic leads from Control → Admin.",
    )
    st.stop()

# ---------------------------------------------------------------------------
# Top KPI Row
# ---------------------------------------------------------------------------
total_leads = len(leads)
qualified_count = sum(
    1 for l in leads if l.get("stage") in {"qualified", "test_ride_booked", "negotiation", "converted"}
)
test_rides_count = len([a for a in appointments if a.get("type", "test_ride") == "test_ride"])
converted_count = sum(1 for l in leads if l.get("stage") == "converted")
opted_out_count = sum(1 for l in leads if l.get("opted_out"))

k1, k2, k3, k4, k5 = st.columns(5)
with k1:
    components.kpi_card("Total Leads", total_leads)
with k2:
    components.kpi_card("Qualified", qualified_count)
with k3:
    components.kpi_card("Test Rides Booked", test_rides_count)
with k4:
    components.kpi_card("Converted", converted_count)
with k5:
    components.kpi_card("Opted Out", opted_out_count)

st.divider()

# ---------------------------------------------------------------------------
# Search & Multi-Select Filters
# ---------------------------------------------------------------------------
all_stages = sorted({str(l.get("stage") or "new") for l in leads})
all_statuses = sorted({str(l.get("status") or "active") for l in leads})
all_sources = sorted({str(l.get("source") or "direct") for l in leads})
all_cities = sorted({str(l.get("city") or "Unknown") for l in leads})

s_col, stg_col, sts_col = st.columns([1.4, 1.3, 1.3])
search_q = s_col.text_input("Search leads", placeholder="Name, phone, or city...")
sel_stages = stg_col.multiselect("Stage", all_stages, default=all_stages)
sel_statuses = sts_col.multiselect("Status", all_statuses, default=all_statuses)

src_col, cty_col, scr_col = st.columns([1.3, 1.3, 1.4])
sel_sources = src_col.multiselect("Source", all_sources, default=all_sources)
sel_cities = cty_col.multiselect("City", all_cities, default=all_cities)
score_range = scr_col.slider("Score Range", 0, 100, (0, 100))

q_lower = search_q.strip().lower()
filtered = [
    l for l in leads
    if str(l.get("stage") or "new") in sel_stages
    and str(l.get("status") or "active") in sel_statuses
    and str(l.get("source") or "direct") in sel_sources
    and str(l.get("city") or "Unknown") in sel_cities
    and score_range[0] <= int(l.get("score") or 0) <= score_range[1]
    and (
        not q_lower
        or q_lower in str(l.get("name", "")).lower()
        or q_lower in str(l.get("phone", "")).lower()
        or q_lower in str(l.get("city", "")).lower()
    )
]

if not filtered:
    components.empty_state(
        "🔍",
        "No matching leads",
        "Adjust your search query or filter selections above.",
    )
    st.stop()

# Build dataframe with emoji-prefixed stage and datetime parsing
df_rows = []
for l in filtered:
    stg = str(l.get("stage") or "new")
    df_rows.append(
        {
            "ID": l["id"],
            "Name": l["name"],
            "City": l.get("city") or "—",
            "Source": l.get("source") or "—",
            "Channel": l.get("preferred_channel") or "whatsapp",
            "Stage": f"{_STAGE_EMOJI.get(stg, '⚪')} {stg.replace('_', ' ').title()}",
            "Score": int(l.get("score") or 0),
            "Status": l.get("status") or "active",
            "Consent": bool(l.get("consent")),
            "Opted Out": bool(l.get("opted_out")),
            "Updated": pd.to_datetime(l.get("updated_at") or l.get("created_at"), errors="coerce"),
        }
    )

df_leads = pd.DataFrame(df_rows)

tbl_head, exp_col = st.columns([3, 1], vertical_alignment="center")
with tbl_head:
    st.caption(f"Showing **{len(filtered)}** of {total_leads} leads")
with exp_col:
    st.download_button(
        "⬇️ Export CSV",
        data=df_leads.to_csv(index=False).encode("utf-8"),
        file_name="voltride_leads_filtered.csv",
        mime="text/csv",
        width="stretch",
    )

st.dataframe(
    df_leads,
    width="stretch",
    hide_index=True,
    column_config={
        "ID": st.column_config.NumberColumn("ID", width="small"),
        "Score": st.column_config.ProgressColumn(
            "Score",
            min_value=0,
            max_value=100,
            format="%d",
        ),
        "Updated": st.column_config.DatetimeColumn(
            "Last Updated",
            format="YYYY-MM-DD HH:mm",
        ),
    },
)

st.divider()

# ---------------------------------------------------------------------------
# Lead Detail View & Actions
# ---------------------------------------------------------------------------
lead_ids = [l["id"] for l in filtered]
lead_labels = {
    l["id"]: f"#{l['id']} — {l['name']} ({l.get('city') or 'N/A'}) • {l.get('stage', 'new')}"
    for l in filtered
}
selected_lid = st.selectbox(
    "Inspect Lead Details",
    options=lead_ids,
    format_func=lambda lid: lead_labels[lid],
)

lead_detail = db.get_lead(selected_lid)
if not lead_detail:
    st.error("Lead not found.")
    st.stop()

components.lead_header(lead_detail)

tab_conv, tab_prof, tab_ix, tab_fu, tab_appt = st.tabs(
    [
        "💬 Conversation",
        "🧠 Profile & Intent",
        "📝 Summaries & Dispositions",
        "📬 Follow-up Timeline",
        "📅 Appointments",
    ]
)

with tab_conv:
    msgs = db.get_messages(selected_lid, limit=100)
    if not msgs:
        components.empty_state("💬", "No messages yet", "Open Live Chat to start a conversation with this lead.")
    else:
        for m in msgs:
            role = "user" if m["role"] == "user" else "assistant"
            avatar = "🧑" if role == "user" else "⚡"
            ch = components.CHANNEL_ICONS.get(str(m.get("channel", "whatsapp")).lower(), m.get("channel", "whatsapp"))
            with st.chat_message(role, avatar=avatar):
                st.markdown(m["content"])
                st.caption(f"{ch} • {m.get('ts', '')}")

with tab_prof:
    profile = json.loads(lead_detail.get("profile_json") or "{}")
    ixs = db.get_interactions(lead_id=selected_lid)
    latest_ix = ixs[0] if ixs else {}

    p_col, i_col = st.columns(2, gap="large")
    with p_col:
        st.markdown("**Structured Lead Profile**")
        st.json(
            {
                "id": lead_detail.get("id"),
                "name": lead_detail.get("name"),
                "phone": lead_detail.get("phone"),
                "city": lead_detail.get("city"),
                "source": lead_detail.get("source"),
                "preferred_channel": lead_detail.get("preferred_channel"),
                "consent": bool(lead_detail.get("consent")),
                "opted_out": bool(lead_detail.get("opted_out")),
                "status": lead_detail.get("status"),
                "stage": lead_detail.get("stage"),
                "score": lead_detail.get("score"),
                **profile,
            }
        )
    with i_col:
        st.markdown("**Latest Intent & Sentiment**")
        if not latest_ix:
            components.empty_state("🧠", "No intent data yet", "Run a conversation turn to populate intent and sentiment.")
        else:
            st.markdown(
                f"""
                <div class="vr-card">
                    <div><strong>Intent:</strong> {html.escape(str(latest_ix.get('intent', '—')))}</div>
                    <div style="margin-top:0.35rem;"><strong>Sentiment:</strong> {components.pill_html(str(latest_ix.get('sentiment', 'neutral')).title(), latest_ix.get('sentiment', 'neutral'))}</div>
                    <div style="margin-top:0.35rem;"><strong>Disposition:</strong> {html.escape(str(latest_ix.get('disposition', '—')))}</div>
                    <div style="margin-top:0.5rem;opacity:0.85;">{html.escape(str(latest_ix.get('summary', '')))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

with tab_ix:
    ixs = db.get_interactions(lead_id=selected_lid)
    if not ixs:
        components.empty_state("📝", "No interaction summaries", "Interaction summaries appear after chat turns or session end.")
    else:
        for ix in ixs:
            st.markdown(
                f"""
                <div class="vr-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.3rem;">
                        <strong>{html.escape(str(ix.get('intent', 'interaction')))}</strong>
                        <span style="font-size:0.78rem;opacity:0.7;">{html.escape(str(ix.get('ts', '')))}</span>
                    </div>
                    <div style="margin-bottom:0.35rem;">
                        {components.pill_html(str(ix.get('sentiment', 'neutral')).title(), ix.get('sentiment', 'neutral'))}
                        {components.pill_html(str(ix.get('disposition', 'in_progress')), 'teal')}
                    </div>
                    <div style="font-size:0.88rem;">{html.escape(str(ix.get('summary', '')))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

with tab_fu:
    fus = db.list_followups(lead_id=selected_lid)
    if not fus:
        components.empty_state("📬", "No follow-ups recorded", "Follow-ups scheduled or sent for this lead appear here.")
    else:
        for fu in fus:
            ch_lbl = components.CHANNEL_ICONS.get(str(fu.get("channel", "whatsapp")).lower(), fu.get("channel", "whatsapp"))
            status = str(fu.get("status") or "pending")
            reason = fu.get("reason") or "Scheduled follow-up"
            st.markdown(
                f"""
                <div class="vr-timeline-item">
                    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.35rem;">
                        <span><strong>Attempt {fu.get('attempt_no', 1)}/3</strong> • {ch_lbl}</span>
                        <span>{components.pill_html(status.title(), status)}</span>
                    </div>
                    <div style="font-size:0.8rem;opacity:0.7;margin-top:0.15rem;">Scheduled: {html.escape(str(fu.get('scheduled_at', '')))}</div>
                    <div style="font-size:0.86rem;margin-top:0.25rem;">{html.escape(str(reason))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

with tab_appt:
    lead_appts = [a for a in appointments if a.get("lead_id") == selected_lid]
    if not lead_appts:
        components.empty_state("📅", "No appointments booked", "Booked test rides and callbacks will appear here.")
    else:
        st.dataframe(pd.DataFrame(lead_appts), width="stretch", hide_index=True)

st.divider()

# ---------------------------------------------------------------------------
# CRM Actions: Escalate | Mark Lost | Add Note
# ---------------------------------------------------------------------------
st.markdown("#### Quick CRM Actions")
a1, a2, a3 = st.columns(3, gap="medium")

with a1:
    with st.form(f"esc_form_{selected_lid}"):
        esc_reason = st.text_input("Escalation reason", value="Requested specialist follow-up")
        if st.form_submit_button("🚨 Escalate to human", width="stretch"):
            try:
                db.create_escalation(lead_id=selected_lid, reason=esc_reason.strip() or "Manual escalation")
                db.update_lead(selected_lid, status="needs_human_followup")
                st.success("Escalated to human queue.")
                st.rerun()
            except Exception as exc:
                st.error(f"Failed to escalate: {exc}")

with a2:
    with st.form(f"lost_form_{selected_lid}"):
        lost_reason = st.selectbox("Lost reason", _LOST_REASONS)
        if st.form_submit_button("🔴 Mark lost", width="stretch"):
            try:
                db.update_lead(selected_lid, stage="lost", status="lost")
                db.add_interaction(
                    lead_id=selected_lid,
                    summary=f"Marked lost manually ({lost_reason}).",
                    disposition=lost_reason,
                    intent="manual_close",
                    sentiment="neutral",
                    objections=[lost_reason],
                    stage_after="lost",
                    score_after=0,
                )
                st.success(f"Marked lost ({lost_reason}).")
                st.rerun()
            except Exception as exc:
                st.error(f"Failed to mark lost: {exc}")

with a3:
    with st.form(f"note_form_{selected_lid}", clear_on_submit=True):
        note_text = st.text_input("CRM Note", placeholder="Add a sales ops note...")
        if st.form_submit_button("📝 Add note", width="stretch"):
            if not note_text.strip():
                st.warning("Enter a note before saving.")
            else:
                try:
                    db.add_interaction(
                        lead_id=selected_lid,
                        summary=note_text.strip(),
                        disposition="crm_note",
                        intent="internal_note",
                        sentiment="neutral",
                        objections=[],
                        stage_after=lead_detail.get("stage"),
                        score_after=lead_detail.get("score"),
                    )
                    st.success("Note added.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Failed to save note: {exc}")
