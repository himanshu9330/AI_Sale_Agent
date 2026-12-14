"""
VoltRide Analytics Dashboard — Plotly charts & lead-level disposition summary.
"""

import pandas as pd
import plotly.express as px
import streamlit as st

from core import db, reporting

st.set_page_config(page_title="VoltRide Analytics Dashboard", page_icon="📊", layout="wide")

db.init_db()
metrics = reporting.compute_metrics()
llm_s = metrics["llm_stats"]

st.title("📊 VoltRide Sales & AI Performance Dashboard")

# Top KPI row
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Total Leads", metrics["total_leads"])
k2.metric("Conversations", metrics["conversations"])
k3.metric("Qualified Leads", metrics["qualified_leads"])
k4.metric("Test Rides Booked", metrics["test_rides_booked"])
k5.metric("Conversions", metrics["conversions"])

k6, k7, k8, k9, k10 = st.columns(5)
k6.metric("LLM Cost (USD)", f"${llm_s['total_cost_usd']:.4f}")
k7.metric("Avg / P95 Latency", f"{llm_s['avg_latency_ms']} / {llm_s['p95_latency_ms']} ms")
k8.metric("Cost / Qualified", f"${llm_s['cost_per_qualified_lead']:.4f}")
k9.metric("Fallback Rate", f"{llm_s['fallback_rate_pct']}%")
k10.metric("Error Rate", f"{llm_s['error_rate_pct']}%")

st.divider()

# Row 1: Funnel & Product Demand
c1, c2 = st.columns(2)
with c1:
    st.subheader("Sales Funnel & Drop-off %")
    df_funnel = pd.DataFrame(metrics["funnel"])
    df_funnel["label"] = df_funnel.apply(
        lambda r: f"{r['count']} (-{r['dropoff_pct']}%)" if r["dropoff_pct"] > 0 else f"{r['count']}",
        axis=1,
    )
    fig_funnel = px.funnel(df_funnel, x="count", y="stage", text="label")
    st.plotly_chart(fig_funnel, use_container_width=True)

with c2:
    st.subheader("Product-Level Demand")
    df_prod = pd.DataFrame(
        [{"Product": k, "Demand Score": v} for k, v in metrics["product_demand"].items()]
    )
    fig_prod = px.bar(df_prod, x="Product", y="Demand Score", color="Product", text_auto=True)
    st.plotly_chart(fig_prod, use_container_width=True)

# Row 2: Top Objections & Lost Reasons
c3, c4 = st.columns(2)
with c3:
    st.subheader("Top Objections")
    if metrics["top_objections"]:
        df_obj = pd.DataFrame(
            [{"Objection": k, "Count": v} for k, v in metrics["top_objections"].items()]
        )
        fig_obj = px.bar(df_obj, x="Count", y="Objection", orientation="h", text_auto=True)
        st.plotly_chart(fig_obj, use_container_width=True)
    else:
        st.info("No objections recorded yet.")

with c4:
    st.subheader("Lost-Sale Reasons")
    if metrics["lost_reasons"]:
        df_lost = pd.DataFrame(
            [{"Reason": k, "Count": v} for k, v in metrics["lost_reasons"].items()]
        )
        fig_lost = px.pie(df_lost, names="Reason", values="Count", hole=0.4)
        st.plotly_chart(fig_lost, use_container_width=True)
    else:
        st.info("No lost-sale reasons recorded yet.")

# Row 3: LLM Cost & Latency Trends + Lead Score Distribution
c5, c6 = st.columns(2)
with c5:
    st.subheader("LLM Cost & Latency Trend")
    series = metrics.get("llm_calls_series") or []
    if series:
        df_llm = pd.DataFrame(series)
        fig_lat = px.line(
            df_llm,
            x="id",
            y="latency_ms",
            color="model",
            markers=True,
            labels={"id": "Call #", "latency_ms": "Latency (ms)"},
        )
        st.plotly_chart(fig_lat, use_container_width=True)
    else:
        st.info("No LLM calls logged yet.")

with c6:
    st.subheader("Lead Score Distribution")
    scores = metrics.get("lead_scores") or []
    if scores:
        fig_score = px.histogram(x=scores, nbins=10, labels={"x": "Lead Score (0-100)"})
        st.plotly_chart(fig_score, use_container_width=True)

st.divider()

# Lead-level summary table with automated dispositions
st.subheader("Lead-Level Summary & Automated Dispositions")
leads = db.list_leads()
interactions = db.get_interactions()
latest_by_lead = {}
for ix in interactions:
    if ix["lead_id"] not in latest_by_lead:
        latest_by_lead[ix["lead_id"]] = ix

rows = []
for l in leads:
    ix = latest_by_lead.get(l["id"], {})
    rows.append(
        {
            "ID": l["id"],
            "Name": l["name"],
            "City": l.get("city"),
            "Stage": l.get("stage"),
            "Score": l.get("score"),
            "Status": l.get("status"),
            "Intent": ix.get("intent", "—"),
            "Sentiment": ix.get("sentiment", "—"),
            "Disposition": ix.get("disposition", "—"),
            "Latest Summary": ix.get("summary", "—"),
        }
    )
st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
