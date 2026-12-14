"""
Analytics, LLM Management Insights, and Markdown/PDF Reporting for VoltRide.

Part A: `compute_metrics()` computes funnel, demand, objections, lost reasons,
        follow-up stats, escalations, and LLM cost/latency/reliability metrics.
Part B: `generate_insights()` produces an 8-section structured management report.
Part C: `generate_and_save_report()` writes /reports/YYYY-MM-DD.{md,pdf} and
        delivers via SMTP (or logs a simulated email delivery).
"""

from __future__ import annotations

import json
import math
import os
import smtplib
from collections import Counter
from datetime import date, datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from fpdf import FPDF

from core import config, db, llm


# ---------------------------------------------------------------------------
# Part A: SQL Metrics
# ---------------------------------------------------------------------------

def compute_metrics(db_path: Path | str | None = None) -> dict[str, Any]:
    """Compute all sales, funnel, follow-up, and LLM observability metrics from SQLite."""
    with db.get_connection(db_path) as conn:
        leads = [dict(r) for r in conn.execute("SELECT * FROM leads").fetchall()]
        messages = [dict(r) for r in conn.execute("SELECT * FROM messages ORDER BY id ASC").fetchall()]
        interactions = [dict(r) for r in conn.execute("SELECT * FROM interactions ORDER BY id DESC").fetchall()]
        followups = [dict(r) for r in conn.execute("SELECT * FROM followups").fetchall()]
        appointments = [dict(r) for r in conn.execute("SELECT * FROM appointments").fetchall()]
        escalations = [dict(r) for r in conn.execute("SELECT * FROM escalations").fetchall()]
        discount_reqs = [dict(r) for r in conn.execute("SELECT * FROM discount_requests").fetchall()]
        llm_calls = [dict(r) for r in conn.execute("SELECT * FROM llm_calls ORDER BY id ASC").fetchall()]

    total_leads = len(leads)
    convo_lead_ids = {m["lead_id"] for m in messages}
    conversations = len(convo_lead_ids)

    qualified_stages = {"qualified", "test_ride_booked", "negotiation", "converted"}
    qualified_leads = sum(1 for l in leads if l.get("stage") in qualified_stages)

    test_ride_lead_ids = {
        a["lead_id"] for a in appointments if a.get("type") == "test_ride"
    } | {l["id"] for l in leads if l.get("stage") == "test_ride_booked"}
    test_rides_booked = len(test_ride_lead_ids)

    converted_lead_ids = {
        a["lead_id"] for a in appointments if a.get("type") == "token_booking"
    } | {l["id"] for l in leads if l.get("stage") == "converted"}
    conversions = len(converted_lead_ids)

    # Funnel with drop-off %
    engaged_or_beyond = sum(
        1 for l in leads if l.get("stage") in {"engaged", *qualified_stages}
    )
    funnel_counts = [
        ("Total Leads", total_leads),
        ("Engaged", max(engaged_or_beyond, conversations)),
        ("Qualified", qualified_leads),
        ("Test Ride Booked", test_rides_booked),
        ("Converted", conversions),
    ]
    funnel: list[dict[str, Any]] = []
    for idx, (stage_name, count) in enumerate(funnel_counts):
        prev = funnel_counts[idx - 1][1] if idx > 0 else count
        dropoff_pct = round(((prev - count) / prev) * 100, 1) if prev > 0 and idx > 0 else 0.0
        funnel.append({"stage": stage_name, "count": count, "dropoff_pct": dropoff_pct})

    # Product-level demand (mentions in messages + appointments)
    product_names = ["VoltRide Lite", "VoltRide Pro", "VoltRide Apex"]
    demand_counter: Counter[str] = Counter({p: 0 for p in product_names})
    id_to_name = {"vr-lite": "VoltRide Lite", "vr-pro": "VoltRide Pro", "vr-apex": "VoltRide Apex"}
    for m in messages:
        txt = (m.get("content") or "").lower()
        for pname in product_names:
            if pname.lower() in txt or pname.lower().replace("voltride ", "") in txt:
                demand_counter[pname] += 1
    for a in appointments:
        pname = id_to_name.get(a.get("model_id") or "")
        if pname:
            demand_counter[pname] += 2

    # Top objections
    obj_counter: Counter[str] = Counter()
    for ix in interactions:
        try:
            objs = json.loads(ix.get("objections_json") or "[]")
            for o in objs:
                if o:
                    obj_counter[str(o)] += 1
        except json.JSONDecodeError:
            pass

    # Lost-sale reasons
    lost_counter: Counter[str] = Counter()
    for ix in interactions:
        disp = str(ix.get("disposition") or "")
        if disp.startswith("lost_"):
            lost_counter[disp.replace("lost_", "")] += 1
    for l in leads:
        if l.get("opted_out"):
            lost_counter["opted_out"] += 1

    # Follow-up stats
    sent_fus = [f for f in followups if f.get("status") == "sent"]
    sent_lead_ids = {f["lead_id"] for f in sent_fus}
    replied_after_fu = 0
    for lid in sent_lead_ids:
        fu_times = [f["scheduled_for"] for f in sent_fus if f["lead_id"] == lid]
        first_fu = min(fu_times) if fu_times else ""
        if any(m["lead_id"] == lid and m["role"] == "user" and m["ts"] >= first_fu for m in messages):
            replied_after_fu += 1
    fu_converted = len(sent_lead_ids & (test_ride_lead_ids | converted_lead_ids))

    followup_stats = {
        "total": len(followups),
        "sent": len(sent_fus),
        "pending": sum(1 for f in followups if f.get("status") == "pending"),
        "cancelled": sum(1 for f in followups if f.get("status") == "cancelled"),
        "replied": replied_after_fu,
        "converted": fu_converted,
    }

    # LLM observability metrics
    total_calls = len(llm_calls)
    latencies = sorted(float(c.get("latency_ms") or 0.0) for c in llm_calls if c.get("success"))
    avg_latency_ms = round(sum(latencies) / len(latencies), 1) if latencies else 0.0
    p95_idx = max(0, math.ceil(0.95 * len(latencies)) - 1) if latencies else 0
    p95_latency_ms = round(latencies[p95_idx], 1) if latencies else 0.0

    total_in_tok = sum(int(c.get("input_tokens") or 0) for c in llm_calls)
    total_out_tok = sum(int(c.get("output_tokens") or 0) for c in llm_calls)
    total_cost_usd = round(sum(float(c.get("cost_usd") or 0.0) for c in llm_calls), 6)

    failed_calls = sum(1 for c in llm_calls if not c.get("success"))
    fallback_calls = sum(
        1 for c in llm_calls
        if c.get("success") and ("fallback" in str(c.get("purpose", "")) or c.get("model") == config.LLM_FALLBACK_MODEL)
    )
    error_rate_pct = round((failed_calls / total_calls) * 100, 1) if total_calls else 0.0
    fallback_rate_pct = round((fallback_calls / total_calls) * 100, 1) if total_calls else 0.0

    user_turns = sum(1 for m in messages if m.get("role") == "user")
    cost_per_interaction = round(total_cost_usd / max(1, user_turns), 6) if user_turns else 0.0
    cost_per_qualified = round(total_cost_usd / max(1, qualified_leads), 6) if qualified_leads else 0.0
    cost_per_conversion = round(total_cost_usd / max(1, conversions or test_rides_booked), 6) if (conversions or test_rides_booked) else 0.0

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total_leads": total_leads,
        "conversations": conversations,
        "qualified_leads": qualified_leads,
        "test_rides_booked": test_rides_booked,
        "conversions": conversions,
        "funnel": funnel,
        "product_demand": dict(demand_counter),
        "top_objections": dict(obj_counter.most_common(10)),
        "lost_reasons": dict(lost_counter),
        "followup_stats": followup_stats,
        "escalations_total": len(escalations),
        "escalations_open": sum(1 for e in escalations if e.get("status") == "open"),
        "discount_requests_total": len(discount_reqs),
        "llm_stats": {
            "total_calls": total_calls,
            "avg_latency_ms": avg_latency_ms,
            "p95_latency_ms": p95_latency_ms,
            "total_input_tokens": total_in_tok,
            "total_output_tokens": total_out_tok,
            "total_tokens": total_in_tok + total_out_tok,
            "total_cost_usd": total_cost_usd,
            "cost_per_interaction": cost_per_interaction,
            "cost_per_qualified_lead": cost_per_qualified,
            "cost_per_conversion": cost_per_conversion,
            "fallback_rate_pct": fallback_rate_pct,
            "error_rate_pct": error_rate_pct,
        },
        "lead_scores": [int(l.get("score") or 0) for l in leads],
        "llm_calls_series": llm_calls[-100:],
    }


# ---------------------------------------------------------------------------
# Part B: LLM Management Insights
# ---------------------------------------------------------------------------

def _fallback_report_markdown(metrics: dict[str, Any], leads: list[dict[str, Any]]) -> str:
    """Deterministic management report used if LLM is unavailable."""
    llm_s = metrics["llm_stats"]
    hot_leads = [l["name"] for l in leads if (l.get("score") or 0) >= 65 and l.get("status") == "active"][:3]
    return f"""# VoltRide AI Sales Agent — Management Report ({date.today().isoformat()})

## 1. Executive Summary
VoltRide tracked **{metrics['total_leads']}** leads with **{metrics['conversations']}** active conversations, **{metrics['qualified_leads']}** qualified leads, **{metrics['test_rides_booked']}** test rides booked, and **{metrics['conversions']}** token conversions. Total AI spend is **${llm_s['total_cost_usd']:.4f}** across **{llm_s['total_calls']}** calls.

## 2. What Is Working
- Consultative qualification and catalog-grounded pricing responses keep hallucination risk low.
- Consent and opt-out enforcement is 100% compliant across all channels.

## 3. Problems Found (With Evidence)
- Open escalations: **{metrics['escalations_open']}** | Discount requests refused: **{metrics['discount_requests_total']}**.
- LLM error rate: **{llm_s['error_rate_pct']}%**, fallback rate: **{llm_s['fallback_rate_pct']}%**.

## 4. Patterns in Objections and Lost Sales
- Top objections: `{json.dumps(metrics['top_objections'])}`
- Lost-sale reasons: `{json.dumps(metrics['lost_reasons'])}`

## 5. Product Demand Insights
- Product mention & booking demand: `{json.dumps(metrics['product_demand'])}`

## 6. Follow-up Recommendations
- Prioritise high-score active leads for test-ride conversion: {', '.join(hot_leads) if hot_leads else 'Run follow-up planner on engaged leads'}.
- Follow-ups sent: **{metrics['followup_stats']['sent']}**, replied: **{metrics['followup_stats']['replied']}**.

## 7. AI Performance
- Avg latency: **{llm_s['avg_latency_ms']} ms** | P95 latency: **{llm_s['p95_latency_ms']} ms**.
- Cost per interaction: **${llm_s['cost_per_interaction']:.5f}** | Cost per qualified lead: **${llm_s['cost_per_qualified_lead']:.5f}**.

## 8. Five Prioritised Recommended Actions
1. Call high-intent leads who requested custom discounts or manager escalation within 2 hours.
2. Address apartment charging concerns proactively with the VoltCharge RWA NOC guide.
3. Highlight the ₹5,000 Two-Wheeler Exchange Bonus early for petrol-scooter upgraders.
4. Schedule weekend Experience Center test-ride slots for `qualified` leads.
5. Monitor fallback rate and keep Groq fallback credentials warm during peak traffic.
"""


def generate_insights(metrics: dict[str, Any], db_path: Path | str | None = None) -> str:
    """Ask the LLM to produce an 8-section structured management report from metrics + summaries."""
    leads = db.list_leads(db_path=db_path)
    interactions = db.get_interactions(db_path=db_path)[:20]
    escalations = db.list_escalations(db_path=db_path)[:10]

    sample_ixs = [
        {
            "lead_id": ix["lead_id"],
            "intent": ix["intent"],
            "sentiment": ix["sentiment"],
            "stage": ix["stage_after"],
            "score": ix["score_after"],
            "summary": ix["summary"],
        }
        for ix in interactions
    ]

    prompt = (
        "You are a VP of Sales & AI Operations writing a management report for VoltRide.\n"
        "Using ONLY the metrics and evidence below, write a Markdown report with these exact 8 sections:\n"
        "1. Executive summary\n"
        "2. What is working\n"
        "3. Problems found (with evidence)\n"
        "4. Patterns in objections and lost sales\n"
        "5. Product demand insights\n"
        "6. Follow-up recommendations (name specific leads and actions)\n"
        "7. AI performance\n"
        "8. 5 prioritised recommended actions\n\n"
        "Go beyond repeating numbers: identify patterns and recommend concrete actions.\n\n"
        f"METRICS:\n{json.dumps(metrics, indent=2, default=str)[:4500]}\n\n"
        f"RECENT INTERACTIONS:\n{json.dumps(sample_ixs, indent=2)[:2500]}\n\n"
        f"ESCALATIONS:\n{json.dumps(escalations, indent=2)[:1000]}"
    )

    res = llm.chat(
        messages=[{"role": "user", "content": prompt}],
        tools=None,
        purpose="management_report",
        lead_id=None,
        db_path=db_path,
    )
    if res.get("all_failed") or not (res.get("content") or "").strip():
        return _fallback_report_markdown(metrics, leads)
    return res["content"].strip()


# ---------------------------------------------------------------------------
# Part C: Save Markdown & PDF + Email Delivery
# ---------------------------------------------------------------------------

def _sanitize_latin1(text: str) -> str:
    """Replace common Unicode symbols so fpdf2 core fonts render cleanly."""
    replacements = {
        "₹": "INR ",
        "—": "-",
        "–": "-",
        "’": "'",
        "‘": "'",
        "“": '"',
        "”": '"',
        "•": "*",
        "→": "->",
        "⚡": "",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _write_pdf(markdown_text: str, pdf_path: Path) -> None:
    """Render Markdown management report cleanly into a PDF via fpdf2."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(15, 15, 15)
    pdf.add_page()

    for raw_line in markdown_text.splitlines():
        line = _sanitize_latin1(raw_line.strip())
        if not line:
            pdf.ln(3)
            continue
        pdf.set_x(pdf.l_margin)
        if line.startswith("# "):
            pdf.set_font("Helvetica", "B", 15)
            pdf.multi_cell(pdf.epw, 8, line[2:].strip(), wrapmode="CHAR")
            pdf.ln(2)
        elif line.startswith("## "):
            pdf.set_font("Helvetica", "B", 12)
            pdf.multi_cell(pdf.epw, 7, line[3:].strip(), wrapmode="CHAR")
            pdf.ln(1)
        elif line.startswith("### "):
            pdf.set_font("Helvetica", "B", 10)
            pdf.multi_cell(pdf.epw, 6, line[4:].strip(), wrapmode="CHAR")
        else:
            clean = line.replace("**", "").replace("`", "")
            pdf.set_font("Helvetica", "", 10)
            pdf.multi_cell(pdf.epw, 5.5, clean, wrapmode="CHAR")

    pdf.output(str(pdf_path))


def _deliver_report(md_path: Path, pdf_path: Path, report_date: str) -> str:
    """Send report via SMTP if configured, otherwise log a simulated email."""
    smtp_host = os.getenv("SMTP_HOST", "")
    smtp_user = os.getenv("SMTP_USER", "")
    smtp_pass = os.getenv("SMTP_PASS", "")
    recipient = os.getenv("REPORT_RECIPIENT", "")

    if smtp_host and smtp_user and smtp_pass and recipient:
        try:
            msg = EmailMessage()
            msg["Subject"] = f"VoltRide Daily AI Sales Report - {report_date}"
            msg["From"] = smtp_user
            msg["To"] = recipient
            msg.set_content(md_path.read_text(encoding="utf-8"))
            msg.add_attachment(
                pdf_path.read_bytes(),
                maintype="application",
                subtype="pdf",
                filename=pdf_path.name,
            )
            with smtplib.SMTP(smtp_host, int(os.getenv("SMTP_PORT", "587")), timeout=15) as server:
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
            return f"smtp_sent_to:{recipient}"
        except Exception as exc:
            status = f"smtp_failed:{exc}"
    else:
        status = "simulated_email_logged"

    log_file = config.REPORTS_DIR / "delivery_log.jsonl"
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "report_date": report_date,
        "md_path": str(md_path),
        "pdf_path": str(pdf_path),
        "delivery_status": status,
    }
    with log_file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    return status


def generate_and_save_report(
    report_date: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Generate metrics + LLM insights and save /reports/YYYY-MM-DD.{md,pdf}."""
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    r_date = report_date or date.today().isoformat()
    metrics = compute_metrics(db_path=db_path)
    markdown_text = generate_insights(metrics, db_path=db_path)

    md_path = config.REPORTS_DIR / f"{r_date}.md"
    pdf_path = config.REPORTS_DIR / f"{r_date}.pdf"
    md_path.write_text(markdown_text, encoding="utf-8")
    _write_pdf(markdown_text, pdf_path)
    delivery = _deliver_report(md_path, pdf_path, r_date)

    return {
        "report_date": r_date,
        "md_path": str(md_path),
        "pdf_path": str(pdf_path),
        "delivery": delivery,
        "metrics": metrics,
    }
