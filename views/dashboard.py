"""
VoltRide Analytics Dashboard — Executive KPIs, 10 Plotly charts, and lead-level dispositions.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from core import config, db, reporting
from ui import components

_BRAND_PALETTE = ["#00C896", "#38BDF8", "#A855F7", "#F59E0B", "#22C55E", "#EF4444"]


def _style_fig(fig: go.Figure, height: int = 330) -> go.Figure:
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=height,
        margin=dict(l=16, r=16, t=28, b=16),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


@st.cache_data(ttl=15)
def _load_dashboard_data() -> dict:
    metrics = reporting.compute_metrics()
    leads = db.list_leads()
    interactions = db.get_interactions()
    followups = db.list_followups()
    eval_runs = db.list_eval_runs()
    llm_calls = db.list_llm_calls(limit=500)
    return {
        "metrics": metrics,
        "leads": leads,
        "interactions": interactions,
        "followups": followups,
        "eval_runs": eval_runs,
        "llm_calls": llm_calls,
    }


components.section_header(
    "Sales & AI Performance Dashboard",
    "Funnel conversion, product demand, objections, LLM latency/cost, and follow-up effectiveness",
)

# Top controls: Date range filter + Auto-refresh toggle
f_col, r_col = st.columns([2.5, 1], vertical_alignment="center")
with f_col:
    today = date.today()
    date_range = st.date_input(
        "Date Range",
        value=(today - timedelta(days=30), today),
    )
with r_col:
    auto_refresh = st.toggle("Auto-refresh (30s)", value=False)


def _render_dashboard() -> None:
    try:
        data = _load_dashboard_data()
    except Exception as exc:
        st.error(f"Could not load dashboard metrics: {exc}")
        return

    metrics = data["metrics"]
    leads = data["leads"]
    interactions = data["interactions"]
    followups = data["followups"]
    eval_runs = data["eval_runs"]
    llm_calls = data["llm_calls"]
    llm_s = metrics["llm_stats"]

    # Date filtering for time-series / leads if tuple provided
    start_d = date_range[0] if isinstance(date_range, tuple) and len(date_range) >= 1 else None
    end_d = date_range[1] if isinstance(date_range, tuple) and len(date_range) >= 2 else start_d

    # Hallucination rate from latest eval run
    hallucination_rate = "—"
    if eval_runs:
        try:
            details = json.loads(eval_runs[0].get("details_json") or "[]")
            if details:
                hal_fails = sum(
                    1 for d in details
                    if any("hallucin" in str(f).lower() or "price" in str(f).lower() for f in d.get("failures", []))
                )
                hallucination_rate = f"{round((hal_fails / len(details)) * 100, 1)}%"
        except Exception:
            hallucination_rate = "—"

    total_leads = max(1, metrics["total_leads"])
    conv_rate = round((metrics["conversions"] / total_leads) * 100, 1)
    qual_rate = round((metrics["qualified_leads"] / total_leads) * 100, 1)
    cost_per_conv = (
        f"${(llm_s['total_cost_usd'] / metrics['conversions']):.4f}"
        if metrics["conversions"] > 0
        else "$0.0000"
    )

    # KPI Row
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    with k1:
        components.kpi_card("Total Leads", metrics["total_leads"], delta=f"• {metrics['conversations']} active chats")
    with k2:
        components.kpi_card("Conversion Rate", f"{conv_rate}%", delta=f"{metrics['conversions']} converted")
    with k3:
        components.kpi_card("Qualified Rate", f"{qual_rate}%", delta=f"{metrics['qualified_leads']} qualified")
    with k4:
        components.kpi_card("Avg Latency", f"{llm_s['avg_latency_ms']} ms", delta=f"• P95 {llm_s['p95_latency_ms']} ms")
    with k5:
        components.kpi_card("Cost / Conversion", cost_per_conv, delta=f"• Total ${llm_s['total_cost_usd']:.4f}")
    with k6:
        components.kpi_card("Hallucination Rate", hallucination_rate, delta="• Latest eval run")

    st.divider()

    # Row 1: Sales Funnel | Product Demand
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        st.markdown("#### Sales Funnel & Drop-off %")
        df_funnel = pd.DataFrame(metrics["funnel"])
        df_funnel["label"] = df_funnel.apply(
            lambda r: f"{r['count']} (-{r['dropoff_pct']}%)" if r["dropoff_pct"] > 0 else f"{r['count']}",
            axis=1,
        )
        fig_funnel = px.funnel(df_funnel, x="count", y="stage", text="label", color_discrete_sequence=[_BRAND_PALETTE[0]])
        st.plotly_chart(_style_fig(fig_funnel), width="stretch")

    with c2:
        st.markdown("#### Product Demand")
        df_prod = pd.DataFrame(
            [{"Product": k, "Demand": v} for k, v in metrics["product_demand"].items()]
        )
        fig_prod = px.bar(
            df_prod,
            x="Product",
            y="Demand",
            color="Product",
            text_auto=True,
            color_discrete_sequence=_BRAND_PALETTE,
        )
        st.plotly_chart(_style_fig(fig_prod), width="stretch")

    # Row 2: Top Objections | Lost-Sale Reasons Donut
    c3, c4 = st.columns(2, gap="medium")
    with c3:
        st.markdown("#### Top Objections")
        if metrics["top_objections"]:
            df_obj = pd.DataFrame(
                [{"Objection": k, "Count": v} for k, v in metrics["top_objections"].items()]
            )
            fig_obj = px.bar(
                df_obj,
                x="Count",
                y="Objection",
                orientation="h",
                text_auto=True,
                color_discrete_sequence=[_BRAND_PALETTE[3]],
            )
            st.plotly_chart(_style_fig(fig_obj), width="stretch")
        else:
            components.empty_state("💬", "No objections recorded", "Objections appear as leads discuss pricing or competitors.")

    with c4:
        st.markdown("#### Lost-Sale Reasons")
        if metrics["lost_reasons"]:
            df_lost = pd.DataFrame(
                [{"Reason": k, "Count": v} for k, v in metrics["lost_reasons"].items()]
            )
            fig_lost = px.pie(
                df_lost,
                names="Reason",
                values="Count",
                hole=0.48,
                color_discrete_sequence=_BRAND_PALETTE,
            )
            st.plotly_chart(_style_fig(fig_lost), width="stretch")
        else:
            components.empty_state("🟢", "No lost-sale reasons", "Lost reasons appear when leads opt out or close.")

    # Row 3: Lead Score Histogram | Stage Distribution Over Time
    c5, c6 = st.columns(2, gap="medium")
    with c5:
        st.markdown("#### Lead Score Distribution")
        scores = metrics.get("lead_scores") or []
        if scores:
            fig_score = px.histogram(
                x=scores,
                nbins=10,
                labels={"x": "Lead Score (0–100)", "y": "Leads"},
                color_discrete_sequence=[_BRAND_PALETTE[0]],
            )
            st.plotly_chart(_style_fig(fig_score), width="stretch")
        else:
            components.empty_state("📊", "No lead scores yet", "Leads will appear here once seeded.")

    with c6:
        st.markdown("#### Stage Distribution Over Time")
        if leads:
            df_l = pd.DataFrame(leads)
            ts_series = df_l["updated_at"] if "updated_at" in df_l.columns else (
                df_l["last_contacted_at"] if "last_contacted_at" in df_l.columns else df_l["created_at"]
            )
            df_l["date"] = pd.to_datetime(ts_series.fillna(df_l["created_at"]), errors="coerce").dt.date
            if start_d and end_d:
                df_l = df_l[(df_l["date"] >= start_d) & (df_l["date"] <= end_d)]
            if not df_l.empty:
                df_stg = df_l.groupby(["date", "stage"]).size().reset_index(name="count")
                fig_stg = px.area(
                    df_stg,
                    x="date",
                    y="count",
                    color="stage",
                    color_discrete_sequence=_BRAND_PALETTE,
                )
                st.plotly_chart(_style_fig(fig_stg), width="stretch")
            else:
                components.empty_state("📅", "No leads in selected date range", "Widen the date range above.")

    # Row 4: Latency (Avg & P95) Trend | Cost Per Day Trend
    c7, c8 = st.columns(2, gap="medium")
    with c7:
        st.markdown("#### LLM Latency Trend (Avg & P95)")
        if llm_calls:
            df_c = pd.DataFrame(llm_calls)
            ts_key = next((k for k in ("timestamp", "ts", "created_at") if k in df_c.columns), None)
            df_c["date"] = (
                pd.to_datetime(df_c[ts_key], errors="coerce").dt.date
                if ts_key
                else pd.Timestamp.utcnow().date()
            )
            df_lat = (
                df_c.groupby("date")["latency_ms"]
                .agg(avg="mean", p95=lambda s: float(s.quantile(0.95)))
                .reset_index()
            )
            fig_lat = px.line(
                df_lat,
                x="date",
                y=["avg", "p95"],
                markers=True,
                labels={"value": "Latency (ms)", "date": "Date", "variable": "Metric"},
                color_discrete_sequence=[_BRAND_PALETTE[0], _BRAND_PALETTE[3]],
            )
            st.plotly_chart(_style_fig(fig_lat), width="stretch")
        else:
            components.empty_state("⚡", "No LLM calls logged", "Start a chat to record latency metrics.")

    with c8:
        st.markdown("#### Cost Per Day Trend (USD)")
        if llm_calls:
            df_c = pd.DataFrame(llm_calls)
            ts_key = next((k for k in ("timestamp", "ts", "created_at") if k in df_c.columns), None)
            df_c["date"] = (
                pd.to_datetime(df_c[ts_key], errors="coerce").dt.date
                if ts_key
                else pd.Timestamp.utcnow().date()
            )
            df_cost = df_c.groupby("date")["cost_usd"].sum().reset_index()
            fig_cost = px.bar(
                df_cost,
                x="date",
                y="cost_usd",
                labels={"cost_usd": "Cost (USD)", "date": "Date"},
                color_discrete_sequence=[_BRAND_PALETTE[1]],
            )
            st.plotly_chart(_style_fig(fig_cost), width="stretch")
        else:
            components.empty_state("💵", "No cost data yet", "LLM cost per day appears after live turns.")

    # Row 5: Model Usage Split (Primary vs Fallback) | Follow-up Effectiveness
    c9, c10 = st.columns(2, gap="medium")
    with c9:
        st.markdown("#### Model Usage Split (Primary vs Fallback)")
        if llm_calls:
            df_c = pd.DataFrame(llm_calls)
            df_c["tier"] = df_c.apply(
                lambda r: "Fallback"
                if ("fallback" in str(r.get("purpose", "")).lower() or r.get("model") == config.LLM_FALLBACK_MODEL)
                else "Primary",
                axis=1,
            )
            df_tier = df_c["tier"].value_counts().reset_index()
            df_tier.columns = ["Tier", "Calls"]
            fig_tier = px.pie(
                df_tier,
                names="Tier",
                values="Calls",
                hole=0.48,
                color="Tier",
                color_discrete_map={"Primary": "#00C896", "Fallback": "#F59E0B"},
            )
            st.plotly_chart(_style_fig(fig_tier), width="stretch")
        else:
            components.empty_state("🤖", "No model telemetry", "Model split appears after LLM calls.")

    with c10:
        st.markdown("#### Follow-up Effectiveness")
        sent_cnt = sum(1 for f in followups if f.get("status") == "sent")
        sent_lead_ids = {f.get("lead_id") for f in followups if f.get("status") == "sent"}
        replied_cnt = sum(
            1 for l in leads
            if l["id"] in sent_lead_ids and l.get("stage") in {"engaged", "qualified", "test_ride_booked", "negotiation", "converted"}
        )
        fu_conv_cnt = sum(1 for l in leads if l["id"] in sent_lead_ids and l.get("stage") == "converted")
        df_eff = pd.DataFrame(
            [
                {"Stage": "Sent", "Count": sent_cnt},
                {"Stage": "Replied / Progressed", "Count": replied_cnt},
                {"Stage": "Converted", "Count": fu_conv_cnt},
            ]
        )
        fig_eff = px.bar(
            df_eff,
            x="Stage",
            y="Count",
            text_auto=True,
            color="Stage",
            color_discrete_sequence=[_BRAND_PALETTE[1], _BRAND_PALETTE[0], _BRAND_PALETTE[4]],
        )
        st.plotly_chart(_style_fig(fig_eff), width="stretch")

    st.divider()

    # Bottom Table: Lead-level Dispositions
    st.markdown("#### Lead-Level Dispositions")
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
                "City": l.get("city") or "—",
                "Stage": l.get("stage") or "new",
                "Score": int(l.get("score") or 0),
                "Intent": ix.get("intent", "—"),
                "Sentiment": ix.get("sentiment", "—"),
                "Disposition": ix.get("disposition", "—"),
                "One-Line Summary": ix.get("summary", "No interaction logged yet."),
            }
        )
    st.dataframe(
        pd.DataFrame(rows),
        width="stretch",
        hide_index=True,
        column_config={
            "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d"),
        },
    )


if auto_refresh:
    @st.fragment(run_every=30)
    def _auto_dash() -> None:
        _render_dashboard()

    _auto_dash()
else:
    _render_dashboard()
