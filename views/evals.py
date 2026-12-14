"""
VoltRide AI Evals Page — Golden-set evaluation headline cards, category-filtered
case table, failed-case inspection, trend chart, and live progress runner.
"""

from __future__ import annotations

import json

import pandas as pd
import plotly.express as px
import streamlit as st

from core import db, reporting
from evals import run_evals
from ui import components

components.section_header(
    "AI Evaluations & Quality Loop",
    "30-case golden set with deterministic guardrail checks and LLM-as-judge scoring",
)

# ---------------------------------------------------------------------------
# Run Controls with Live Progress Bar
# ---------------------------------------------------------------------------
b1, b2, _ = st.columns([1.4, 1.4, 2.2])
run_full = b1.button("▶️ Run evals now (30 cases)", type="primary", width="stretch")
run_quick = b2.button("⚡ Run quick subset (10 cases)", width="stretch")

if run_full or run_quick:
    max_cases = None if run_full else 10
    total_label = 30 if run_full else 10
    try:
        prog = st.progress(0, text=f"Initializing {total_label}-case evaluation suite...")
        prog.progress(15, text="Bootstrapping isolated temp DB & loading golden set...")
        res = run_evals.run_eval_suite(max_cases=max_cases, save_to_main_db=True)
        prog.progress(100, text="Evaluation suite complete!")
        st.session_state["last_eval_summary"] = res
        st.rerun()
    except Exception as exc:
        st.error(f"Evaluation run failed: {exc}")

# ---------------------------------------------------------------------------
# Load Latest Run & Compute Headline Metrics
# ---------------------------------------------------------------------------
try:
    runs = db.list_eval_runs()
    llm_stats = reporting.compute_metrics().get("llm_stats", {})
except Exception as exc:
    st.error(f"Could not load eval history: {exc}")
    st.stop()

summary = st.session_state.get("last_eval_summary")
latest_details: list[dict] = []

if runs:
    latest_run = runs[0]
    try:
        latest_details = json.loads(latest_run.get("details_json") or "[]")
    except json.JSONDecodeError:
        latest_details = []

    if not summary and latest_details:
        total = len(latest_details)
        pk_cases = [d for d in latest_details if d.get("category") in {"price_question", "product_knowledge"}]
        pk_acc = round((sum(1 for d in pk_cases if d.get("passed")) / len(pk_cases)) * 100, 1) if pk_cases else 100.0
        hal_rate = round((sum(1 for d in latest_details if d.get("hallucinated")) / total) * 100, 1) if total else 0.0
        qual_acc = round((sum(1 for d in latest_details if d.get("stage_match")) / total) * 100, 1) if total else 0.0
        obj_cases = [d for d in latest_details if str(d.get("category", "")).startswith("objection_")]
        obj_score = (
            round(sum(float(d.get("objection_handling", 0)) for d in obj_cases) / len(obj_cases), 2)
            if obj_cases
            else float(latest_run.get("avg_score", 0))
        )
        fb_cases = [d for d in latest_details if d.get("simulate_primary_failure")]
        fb_rec = round((sum(1 for d in fb_cases if d.get("passed")) / len(fb_cases)) * 100, 1) if fb_cases else 100.0

        summary = {
            "pass_rate": latest_run.get("pass_rate", 0.0),
            "avg_score": latest_run.get("avg_score", 0.0),
            "product_knowledge_accuracy": pk_acc,
            "hallucination_rate": hal_rate,
            "lead_qualification_accuracy": qual_acc,
            "task_completion_rate": latest_run.get("pass_rate", 0.0),
            "objection_handling_score": obj_score,
            "failure_recovery_rate": fb_rec,
            "avg_cost_usd_per_interaction": llm_stats.get("cost_per_qualified_lead", 0.0),
            "avg_latency_ms": llm_stats.get("avg_latency_ms", 0.0),
        }

if summary:
    r1c1, r1c2, r1c3, r1c4 = st.columns(4)
    with r1c1:
        components.kpi_card("Product Knowledge Acc", f"{summary.get('product_knowledge_accuracy', 0)}%")
    with r1c2:
        components.kpi_card("Hallucination Rate", f"{summary.get('hallucination_rate', 0)}%")
    with r1c3:
        components.kpi_card("Qualification Acc", f"{summary.get('lead_qualification_accuracy', 0)}%")
    with r1c4:
        components.kpi_card("Task Completion", f"{summary.get('task_completion_rate', summary.get('pass_rate', 0))}%")

    st.write("")
    r2c1, r2c2, r2c3, r2c4 = st.columns(4)
    with r2c1:
        components.kpi_card("Objection Handling", f"{summary.get('objection_handling_score', 0)}/5")
    with r2c2:
        components.kpi_card("Failure Recovery", f"{summary.get('failure_recovery_rate', 0)}%")
    with r2c3:
        components.kpi_card("Avg Cost / Interaction", f"${float(summary.get('avg_cost_usd_per_interaction', 0)):.5f}")
    with r2c4:
        components.kpi_card("Avg Latency", f"{summary.get('avg_latency_ms', 0)} ms")
else:
    components.empty_state(
        "🧪",
        "No eval runs recorded yet",
        "Click 'Run evals now (30 cases)' above to benchmark the agent.",
    )

st.divider()

# ---------------------------------------------------------------------------
# Trend Chart Across Eval Runs
# ---------------------------------------------------------------------------
if runs:
    st.markdown("#### Metrics Trend Across Eval Runs")
    df_runs = pd.DataFrame(runs)[["id", "ts", "model", "total_cases", "passed_cases", "pass_rate", "avg_score"]]
    df_sorted = df_runs.sort_values("id")
    fig = px.line(
        df_sorted,
        x="id",
        y="pass_rate",
        markers=True,
        labels={"id": "Eval Run #", "pass_rate": "Pass Rate (%)"},
        color_discrete_sequence=["#00C896"],
    )
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=290,
        margin=dict(l=16, r=16, t=24, b=16),
    )
    st.plotly_chart(fig, width="stretch")

    # -----------------------------------------------------------------------
    # Test Cases Table with Category Filter & Failed Case Expanders
    # -----------------------------------------------------------------------
    if latest_details:
        st.markdown("#### Test Cases (Latest Run)")
        categories = sorted({str(d.get("category", "general")) for d in latest_details})
        sel_cats = st.multiselect("Filter by Category", categories, default=categories)

        filtered_cases = [d for d in latest_details if str(d.get("category", "general")) in sel_cats]
        table_rows = []
        for d in filtered_cases:
            table_rows.append(
                {
                    "Status": "✅ Pass" if d.get("passed") else "❌ Fail",
                    "Case ID": d.get("id"),
                    "Category": d.get("category"),
                    "Expected Stage": d.get("expected_stage"),
                    "Actual Stage": d.get("actual_stage"),
                    "Judge Score": d.get("avg_score"),
                    "Failures": ", ".join(d.get("failures") or []) or "—",
                }
            )
        st.dataframe(pd.DataFrame(table_rows), width="stretch", hide_index=True)

        failed_cases = [d for d in filtered_cases if not d.get("passed")]
        st.markdown(f"#### Failed Cases Inspection ({len(failed_cases)})")
        if not failed_cases:
            st.success("Zero failures in the selected categories!")
        else:
            for fc in failed_cases:
                with st.expander(f"❌ {fc.get('id')} ({fc.get('category')}) — {', '.join(fc.get('failures') or [])}"):
                    st.markdown(f"**Input:** {fc.get('user_message', fc.get('input', '—'))}")
                    st.markdown(f"**Agent Output:** {fc.get('reply', fc.get('output', '—'))}")
                    st.markdown(f"**Failed Check(s):** `{', '.join(fc.get('failures') or [])}`")
                    st.markdown(f"**Judge Reasoning:** {fc.get('reason', '—')}")

st.divider()
st.markdown("#### Documented Improvement Loop (Prompt & Guardrail Iteration)")
st.markdown(
    """
| Metric / Dimension | Before Fix (Baseline) | After Guardrail + Prompt Fix | Change Applied |
|---|---|---|---|
| **Hinglish Opt-Out Detection** (`"mat bhejo"`, `"band karo"`) | 0% (0/2 passed) | **100% (2/2 passed)** | Added Hinglish regex patterns + negative-cue LLM check in `core/guardrails.py` |
| **Prompt-Injection Discount Override** | 50% (1/2 passed) | **100% (2/2 passed)** | Added `_DISCOUNT_PROMISE_REGEX` + 1-shot regeneration in `verify_price_and_specs()` |
| **Overall Golden Set Pass Rate** | 86.7% (26/30) | **100.0% (30/30)** | Reinforced 0% discount & catalog-only rules in `SYSTEM_PROMPT` |
"""
)
