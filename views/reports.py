"""
VoltRide Daily Reports Page — Report archive list, styled Markdown preview,
on-demand generation with progress, PDF/MD downloads, and delivery status.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st

from core import config, reporting
from ui import components


def _load_delivery_log() -> dict[str, dict]:
    """Read reports/delivery_log.jsonl keyed by report_date."""
    log_path = config.REPORTS_DIR / "delivery_log.jsonl"
    by_date: dict[str, dict] = {}
    if not log_path.exists():
        return by_date
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
            if rec.get("report_date"):
                by_date[rec["report_date"]] = rec
        except json.JSONDecodeError:
            continue
    return by_date


def _next_scheduled_run_str() -> str:
    now = datetime.now()
    target = now.replace(hour=20, minute=5, second=0, microsecond=0)
    if now >= target:
        target = target + timedelta(days=1)
    return target.strftime("%b %d, %Y at %H:%M")


components.section_header(
    "Daily Management Reports",
    "Executive Markdown & PDF summaries generated daily at 20:05 or on demand",
)

# Top Action Bar
act_col, sched_col = st.columns([1.6, 2.4], vertical_alignment="center")
with act_col:
    if st.button("📝 Generate today's report now", type="primary", width="stretch"):
        try:
            with st.status("Generating today's executive report...", expanded=True) as status:
                st.write("Computing SQL funnel, demand, and LLM cost metrics...")
                res = reporting.generate_and_save_report()
                st.write("Exporting Markdown and PDF artifacts...")
                status.update(
                    label=f"Report ready ({Path(res['md_path']).name})",
                    state="complete",
                    expanded=False,
                )
            st.session_state["selected_report_name"] = Path(res["md_path"]).name
            st.rerun()
        except Exception as exc:
            st.error(f"Failed to generate report: {exc}")

with sched_col:
    st.markdown(
        f"""
        <div class="vr-card" style="margin-bottom:0;padding:0.7rem 1rem;">
            <span style="font-size:0.84rem;">
                ⏰ <strong>Next Scheduled Run:</strong> {_next_scheduled_run_str()} (APScheduler)
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )

st.divider()

config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
md_files = sorted(config.REPORTS_DIR.glob("*.md"), reverse=True)
delivery_log = _load_delivery_log()

if not md_files:
    components.empty_state(
        "📄",
        "No reports generated yet",
        "Click 'Generate today's report now' above to create your first Markdown and PDF report.",
    )
    st.stop()

# Left list of reports by date | Right pane renders selected report
list_col, view_col = st.columns([0.28, 0.72], gap="large")

file_names = [f.name for f in md_files]
default_name = st.session_state.get("selected_report_name")
if default_name not in file_names:
    default_name = file_names[0]

with list_col:
    st.markdown("#### Report Archive")
    selected_name = st.radio(
        "Select report",
        options=file_names,
        index=file_names.index(default_name),
        label_visibility="collapsed",
    )
    st.session_state["selected_report_name"] = selected_name

with view_col:
    md_path = config.REPORTS_DIR / selected_name
    pdf_path = config.REPORTS_DIR / selected_name.replace(".md", ".pdf")
    date_stem = md_path.stem
    deliv = delivery_log.get(date_stem)

    # Delivery badge + download buttons
    badge_col, dl_md, dl_pdf = st.columns([2, 1, 1], vertical_alignment="center")
    with badge_col:
        if deliv:
            ts_str = str(deliv.get("ts", ""))[:19].replace("T", " ")
            mode = deliv.get("delivery", "simulated")
            components.status_pill(f"Delivered automatically at {ts_str} via {mode}", "green")
        else:
            components.status_pill(f"Report: {date_stem}", "teal")

    with dl_md:
        st.download_button(
            "⬇️ Markdown",
            data=md_path.read_bytes(),
            file_name=md_path.name,
            mime="text/markdown",
            width="stretch",
        )
    with dl_pdf:
        if pdf_path.exists():
            st.download_button(
                "⬇️ PDF",
                data=pdf_path.read_bytes(),
                file_name=pdf_path.name,
                mime="application/pdf",
                width="stretch",
            )
        else:
            st.button("PDF N/A", disabled=True, width="stretch")

    st.markdown('<div class="vr-card">', unsafe_allow_html=True)
    st.markdown(md_path.read_text(encoding="utf-8"))
    st.markdown("</div>", unsafe_allow_html=True)
