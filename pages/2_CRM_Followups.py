"""
VoltRide CRM & Follow-ups Page — Lead pipeline, detail view, follow-up queue,
human escalations, simulated clock, and manual follow-up engine trigger.
"""

import json
import pandas as pd
import streamlit as st

from core import db, followup

st.set_page_config(page_title="VoltRide CRM & Follow-ups", page_icon="📋", layout="wide")

db.init_db()

st.title("📋 Leads CRM & Follow-up Engine")

# ---------------------------------------------------------------------------
# Simulated Clock & Engine Trigger Bar
# ---------------------------------------------------------------------------
sim_now = followup.get_simulated_now()
c_clock, c_hrs, c_adv, c_rst, c_run = st.columns([2.2, 1, 1.3, 0.9, 1.6])
with c_clock:
    st.metric("Simulated Clock", sim_now.strftime("%Y-%m-%d %H:%M"))
with c_hrs:
    adv_hours = st.number_input("Hours", min_value=1, max_value=168, value=24, step=1, label_visibility="collapsed")
with c_adv:
    if st.button("⏩ Advance Time", use_container_width=True):
        new_dt = followup.advance_simulated_time(float(adv_hours))
        st.success(f"Clock advanced to {new_dt.strftime('%Y-%m-%d %H:%M')}")
        st.rerun()
with c_rst:
    if st.button("↺ Reset", use_container_width=True):
        followup.reset_simulated_time()
        st.rerun()
with c_run:
    if st.button("🚀 Run Follow-up Engine Now", type="primary", use_container_width=True):
        with st.spinner("Running follow-up planner..."):
            res = followup.plan_followups(now=followup.get_simulated_now())
        st.session_state["last_followup_run"] = res
        st.rerun()

if "last_followup_run" in st.session_state:
    r = st.session_state["last_followup_run"]
    st.info(
        f"Last Run ({r['timestamp']}): Evaluated {r['evaluated']} | "
        f"Sent: {len(r['sent'])} | Skipped: {len(r['skipped'])} | "
        f"Escalated: {len(r['escalated'])} | Marked Lost: {len(r['marked_lost'])}"
    )

st.divider()

# ---------------------------------------------------------------------------
# Tabs: Leads CRM | Follow-up Queue | Escalations
# ---------------------------------------------------------------------------
tab_leads, tab_queue, tab_esc = st.tabs(
    ["👥 Leads CRM & Detail View", "📬 Follow-up Queue", "🚨 Human Escalation Queue"]
)

leads = db.list_leads()

with tab_leads:
    f1, f2, f3 = st.columns(3)
    stages = sorted({l.get("stage", "new") for l in leads})
    statuses = sorted({l.get("status", "active") for l in leads})

    sel_stages = f1.multiselect("Filter Stage", stages, default=stages)
    sel_statuses = f2.multiselect("Filter Status", statuses, default=statuses)
    score_range = f3.slider("Score Range", 0, 100, (0, 100))

    filtered = [
        l for l in leads
        if l.get("stage") in sel_stages
        and l.get("status") in sel_statuses
        and score_range[0] <= int(l.get("score", 0)) <= score_range[1]
    ]

    if filtered:
        df_leads = pd.DataFrame(filtered)[
            ["id", "name", "city", "preferred_channel", "stage", "score", "status", "consent", "opted_out"]
        ]
        st.dataframe(df_leads, use_container_width=True, hide_index=True)

        st.subheader("Lead Detail View")
        lead_map = {f"#{l['id']} — {l['name']} ({l['stage']})": l["id"] for l in filtered}
        picked = st.selectbox("Inspect Lead", list(lead_map.keys()))
        lid = lead_map[picked]
        lead_detail = db.get_lead(lid) or {}

        d1, d2 = st.columns([1.2, 1.8], gap="large")
        with d1:
            st.markdown("**Profile & Status**")
            profile = json.loads(lead_detail.get("profile_json") or "{}")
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
            st.markdown("**Interaction Summaries**")
            ixs = db.get_interactions(lead_id=lid)
            if not ixs:
                st.caption("No interaction summaries yet.")
            for ix in ixs[:5]:
                st.write(f"- `{ix['ts']}` **{ix['intent']}** ({ix['sentiment']}): {ix['summary']}")

        with d2:
            st.markdown("**Full Conversation**")
            msgs = db.get_messages(lid, limit=100)
            if not msgs:
                st.caption("No messages yet.")
            else:
                for m in msgs:
                    st.markdown(f"**{m['role'].upper()}** (`{m['channel']}` • {m['ts']}): {m['content']}")

            st.markdown("**Follow-up Timeline**")
            fus = db.list_followups(lead_id=lid)
            if not fus:
                st.caption("No follow-ups recorded for this lead.")
            else:
                st.dataframe(pd.DataFrame(fus), use_container_width=True, hide_index=True)
    else:
        st.info("No leads match the selected filters.")

with tab_queue:
    st.subheader("Follow-up Queue & History")
    all_fus = db.list_followups()
    if all_fus:
        st.dataframe(pd.DataFrame(all_fus), use_container_width=True, hide_index=True)
    else:
        st.info("No follow-ups scheduled or sent yet.")

with tab_esc:
    st.subheader("Human Escalation Queue")
    escs = db.list_escalations()
    if escs:
        st.dataframe(pd.DataFrame(escs), use_container_width=True, hide_index=True)
    else:
        st.info("No human escalations logged yet.")
