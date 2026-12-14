"""
VoltRide Follow-ups Page — Simulated clock controls, hard-rule follow-up engine,
Queue/Sent/Escalations tabs, and outbound message bubble previews.
"""

from __future__ import annotations

import html
import json

import pandas as pd
import streamlit as st

from core import db, followup
from ui import components

components.section_header(
    "Automated Follow-ups",
    "Consent-first follow-up engine with simulated clock controls, skip-rule proof, and escalation queue",
)

try:
    sim_now = followup.get_simulated_now()
    leads_by_id = {l["id"]: l for l in db.list_leads()}
    all_followups = db.list_followups()
    all_escalations = db.list_escalations()
except Exception as exc:
    st.error(f"Unable to load follow-up data: {exc}")
    st.stop()

# ---------------------------------------------------------------------------
# Simulated Clock & Engine Trigger Control Bar
# ---------------------------------------------------------------------------
clk_col, adv_col, run_col = st.columns([1.4, 2.2, 1.4], vertical_alignment="center")

with clk_col:
    components.kpi_card(
        "Simulated Clock",
        sim_now.strftime("%b %d, %H:%M"),
        delta=f"• {sim_now.strftime('%A')}",
        help="Used by the follow-up engine to test 9 AM–8 PM contact hours and 24h cooldowns.",
    )

with adv_col:
    st.caption("Advance simulated time:")
    b1, b2, b3, b4, b5 = st.columns(5)
    if b1.button("+1h", width="stretch"):
        followup.advance_simulated_time(1)
        st.rerun()
    if b2.button("+6h", width="stretch"):
        followup.advance_simulated_time(6)
        st.rerun()
    if b3.button("+24h", width="stretch"):
        followup.advance_simulated_time(24)
        st.rerun()
    if b4.button("+3 days", width="stretch"):
        followup.advance_simulated_time(72)
        st.rerun()
    if b5.button("↺ Reset", width="stretch"):
        followup.reset_simulated_time()
        st.rerun()

with run_col:
    if st.button("🚀 Run follow-up engine now", type="primary", width="stretch"):
        try:
            with st.spinner("Evaluating consent, contact hours, cooldowns & generating messages..."):
                run_res = followup.plan_followups(now=followup.get_simulated_now())
            st.session_state["last_followup_run"] = run_res
            st.rerun()
        except Exception as exc:
            st.error(f"Follow-up engine failed: {exc}")

# ---------------------------------------------------------------------------
# Last Run Results Panel (Contacted, Skipped + Rule, Marked Lost, Escalated)
# ---------------------------------------------------------------------------
last_run = st.session_state.get("last_followup_run")
if last_run:
    st.markdown("#### Latest Follow-up Engine Run")
    r1, r2, r3, r4, r5 = st.columns(5)
    with r1:
        components.kpi_card("Evaluated", last_run.get("evaluated", 0))
    with r2:
        components.kpi_card("Contacted", len(last_run.get("sent", [])))
    with r3:
        components.kpi_card("Skipped (Rules)", len(last_run.get("skipped", [])))
    with r4:
        components.kpi_card("Marked Lost", len(last_run.get("marked_lost", [])))
    with r5:
        components.kpi_card("Escalated", len(last_run.get("escalated", [])))

    skipped_list = last_run.get("skipped") or []
    if skipped_list:
        with st.expander(f"Skipped Leads & Enforced Rules ({len(skipped_list)})", expanded=True):
            skip_rows = []
            for s in skipped_list:
                lid = s.get("lead_id")
                l_info = leads_by_id.get(lid, {})
                skip_rows.append(
                    {
                        "Lead ID": lid,
                        "Lead Name": l_info.get("name", f"Lead #{lid}"),
                        "Stage": l_info.get("stage", "—"),
                        "Consent": bool(l_info.get("consent")),
                        "Opted Out": bool(l_info.get("opted_out")),
                        "Rule That Skipped": s.get("reason", "rule_skip"),
                    }
                )
            st.dataframe(pd.DataFrame(skip_rows), width="stretch", hide_index=True)

    sent_list = last_run.get("sent") or []
    if sent_list:
        st.markdown("**Newly Sent Outbound Messages**")
        for item in sent_list:
            lid = item.get("lead_id")
            l_name = leads_by_id.get(lid, {}).get("name", f"Lead #{lid}")
            ch_lbl = components.CHANNEL_ICONS.get(str(item.get("channel", "whatsapp")).lower(), "💬 WhatsApp")
            st.markdown(
                f"""
                <div class="vr-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                        <strong>{html.escape(l_name)} (#{lid})</strong>
                        <span>{ch_lbl} &nbsp; {components.pill_html(f"Attempt {item.get('attempt_no', 1)}/3", "teal")}</span>
                    </div>
                    <div class="vr-outbound-bubble">{html.escape(str(item.get("message", "")))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

st.divider()

# ---------------------------------------------------------------------------
# Tabs: Queue | Sent | Human Escalations
# ---------------------------------------------------------------------------
pending_fus = [f for f in all_followups if f.get("status") == "pending"]
sent_fus = [f for f in all_followups if f.get("status") == "sent"]
other_fus = [f for f in all_followups if f.get("status") not in {"pending", "sent"}]

tab_q, tab_s, tab_e = st.tabs(
    [
        f"📬 Queue ({len(pending_fus)})",
        f"✅ Sent ({len(sent_fus)})",
        f"🚨 Human Escalations ({len(all_escalations)})",
    ]
)

with tab_q:
    if not pending_fus:
        components.empty_state(
            "📬",
            "No pending follow-ups in queue",
            "Advance the simulated clock or run the follow-up engine to evaluate active leads.",
        )
    else:
        for fu in pending_fus:
            lid = fu.get("lead_id")
            lead = leads_by_id.get(lid, {})
            l_name = lead.get("name", f"Lead #{lid}")
            ch_lbl = components.CHANNEL_ICONS.get(str(fu.get("channel", "whatsapp")).lower(), fu.get("channel", "whatsapp"))
            ixs = db.get_interactions(lead_id=lid)
            context_note = ixs[0].get("summary") if ixs else "Initial follow-up context from lead profile"
            preview_msg = fu.get("message_text") or (
                f"Hi {l_name.split()[0]}, checking in from VoltRide regarding your EV scooter inquiry — "
                "happy to share range details or book a quick test ride!"
            )
            st.markdown(
                f"""
                <div class="vr-card vr-card-accent">
                    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">
                        <div>
                            <strong style="font-size:1rem;">{html.escape(l_name)}</strong>
                            <span style="opacity:0.7;font-size:0.84rem;"> (#{lid} • {html.escape(str(lead.get('city') or 'N/A'))})</span>
                        </div>
                        <div style="display:flex;gap:0.4rem;align-items:center;">
                            {components.pill_html(f"Attempt {fu.get('attempt_no', 1)}/3", "blue")}
                            {components.pill_html(ch_lbl, "teal")}
                        </div>
                    </div>
                    <div style="font-size:0.84rem;margin-top:0.45rem;">
                        <strong>Scheduled:</strong> {html.escape(str(fu.get('scheduled_at', '')))} &nbsp;•&nbsp;
                        <strong>Reason:</strong> {html.escape(str(fu.get('reason') or 'Scheduled check-in'))}
                    </div>
                    <div style="font-size:0.82rem;opacity:0.8;margin-top:0.25rem;">
                        <strong>Context carried forward:</strong> {html.escape(str(context_note))}
                    </div>
                    <div class="vr-outbound-bubble">
                        <div style="font-size:0.72rem;opacity:0.7;margin-bottom:0.2rem;">OUTBOUND PREVIEW</div>
                        {html.escape(str(preview_msg))}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

with tab_s:
    if not sent_fus and not other_fus:
        components.empty_state(
            "✅",
            "No sent follow-ups yet",
            "Click 'Run follow-up engine now' above to dispatch eligible follow-ups.",
        )
    else:
        for fu in (sent_fus + other_fus):
            lid = fu.get("lead_id")
            lead = leads_by_id.get(lid, {})
            l_name = lead.get("name", f"Lead #{lid}")
            ch_lbl = components.CHANNEL_ICONS.get(str(fu.get("channel", "whatsapp")).lower(), fu.get("channel", "whatsapp"))
            status = str(fu.get("status") or "sent")
            msg_text = fu.get("message_text") or fu.get("reason") or "Follow-up dispatched."
            st.markdown(
                f"""
                <div class="vr-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">
                        <strong>{html.escape(l_name)} (#{lid})</strong>
                        <div style="display:flex;gap:0.35rem;">
                            {components.pill_html(f"Attempt {fu.get('attempt_no', 1)}/3", "grey")}
                            {components.pill_html(ch_lbl, "teal")}
                            {components.pill_html(status.title(), status)}
                        </div>
                    </div>
                    <div style="font-size:0.8rem;opacity:0.7;margin-top:0.25rem;">
                        Sent at: {html.escape(str(fu.get('sent_at') or fu.get('scheduled_at') or ''))}
                    </div>
                    <div class="vr-outbound-bubble">{html.escape(str(msg_text))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

with tab_e:
    if not all_escalations:
        components.empty_state(
            "🚨",
            "No human escalations",
            "Escalations triggered by discount requests, outages, or manual handoff appear here.",
        )
    else:
        for esc in all_escalations:
            lid = esc.get("lead_id")
            lead = leads_by_id.get(lid, {})
            l_name = lead.get("name", f"Lead #{lid}")
            status = str(esc.get("status") or "open")
            c_info, c_act = st.columns([4, 1], vertical_alignment="center")
            with c_info:
                st.markdown(
                    f"""
                    <div class="vr-card">
                        <div style="display:flex;justify-content:space-between;align-items:center;">
                            <strong>{html.escape(l_name)} (#{lid})</strong>
                            {components.pill_html(status.title(), status)}
                        </div>
                        <div style="font-size:0.86rem;margin-top:0.3rem;">{html.escape(str(esc.get('reason', '')))}</div>
                        <div style="font-size:0.76rem;opacity:0.65;margin-top:0.2rem;">Logged: {html.escape(str(esc.get('ts', '')))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_act:
                if status == "open":
                    if st.button("Mark Resolved", key=f"res_esc_{esc['id']}", width="stretch"):
                        with db.get_connection() as conn:
                            conn.execute("UPDATE escalations SET status = 'resolved' WHERE id = ?", (esc["id"],))
                            conn.commit()
                        st.rerun()
