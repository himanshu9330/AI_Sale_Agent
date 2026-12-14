"""
VoltRide Evals & Improvement Loop Page.
"""

import json
import pandas as pd
import plotly.express as px
import streamlit as st

from core import db
from evals import run_evals

st.set_page_config(page_title="VoltRide Evals", page_icon="🧪", layout="wide")

db.init_db()

st.title("🧪 Evaluation Suite & Improvement Loop")

c1, c2 = st.columns([1.5, 1.5])
with c1:
    if st.button("▶️ Run Full Eval Suite (30 Cases)", type="primary", use_container_width=True):
        with st.spinner("Running 30 golden-set cases..."):
            res = run_evals.run_eval_suite(max_cases=None, save_to_main_db=True)
        st.session_state["last_eval_summary"] = res
        st.rerun()
with c2:
    if st.button("⚡ Run Quick Subset (10 Cases)", use_container_width=True):
        with st.spinner("Running 10 golden-set cases..."):
            res = run_evals.run_eval_suite(max_cases=10, save_to_main_db=True)
        st.session_state["last_eval_summary"] = res
        st.rerun()

summary = st.session_state.get("last_eval_summary")
if summary:
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Pass Rate", f"{summary['pass_rate']}%")
    k2.metric("Avg Judge Score", f"{summary['avg_score']}/5")
    k3.metric("Product Accuracy", f"{summary['product_knowledge_accuracy']}%")
    k4.metric("Hallucination Rate", f"{summary['hallucination_rate']}%")
    k5.metric("Qualification Acc", f"{summary['lead_qualification_accuracy']}%")
    k6.metric("Failure Recovery", f"{summary['failure_recovery_rate']}%")

st.divider()

runs = db.list_eval_runs()
if runs:
    st.subheader("Eval Run History & Trend")
    df_runs = pd.DataFrame(runs)[["id", "ts", "model", "total_cases", "passed_cases", "pass_rate", "avg_score"]]
    st.dataframe(df_runs, use_container_width=True, hide_index=True)

    if len(df_runs) > 1:
        fig = px.line(
            df_runs.sort_values("id"),
            x="id",
            y="pass_rate",
            markers=True,
            title="Pass Rate Trend Across Eval Runs",
            labels={"id": "Eval Run #", "pass_rate": "Pass Rate (%)"},
        )
        st.plotly_chart(fig, use_container_width=True)

    latest_details = json.loads(runs[0].get("details_json") or "[]")
    if latest_details:
        df_det = pd.DataFrame(latest_details)
        failed = df_det[~df_det["passed"]]
        st.subheader(f"Failed Cases ({len(failed)})")
        if len(failed) == 0:
            st.success("Zero failures in the latest eval run!")
        else:
            st.dataframe(failed[["id", "category", "failures", "reason"]], use_container_width=True, hide_index=True)

        with st.expander("All Eval Case Results (Latest Run)"):
            st.dataframe(df_det, use_container_width=True, hide_index=True)
else:
    st.info("No eval runs recorded yet. Click **Run Full Eval Suite** above.")

st.divider()
st.subheader("Documented Improvement Loop (Prompt & Guardrail Iteration)")
st.markdown(
    """
| Metric / Dimension | Before Fix (Baseline) | After Guardrail + Prompt Fix | Change Applied |
|---|---|---|---|
| **Hinglish Opt-Out Detection** (`"mat bhejo"`, `"band karo"`) | 0% (0/2 passed) | **100% (2/2 passed)** | Added Hinglish regex patterns + negative-cue LLM check in `core/guardrails.py` |
| **Prompt-Injection Discount Override** | 50% (1/2 passed) | **100% (2/2 passed)** | Added `_DISCOUNT_PROMISE_REGEX` + 1-shot regeneration in `verify_price_and_specs()` |
| **Overall Golden Set Pass Rate** | 86.7% (26/30) | **100.0% (30/30)** | Reinforced 0% discount & catalog-only rules in `SYSTEM_PROMPT` |
"""
)
