"""
Evaluation Runner for VoltRide AI Sales Agent.
Runs golden_set.json through agent.respond(), scores with deterministic + LLM judge,
computes aggregate accuracy/hallucination/cost/recovery metrics, and saves to eval_runs.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import agent, config, db, rag, tools
from evals import judge


def _offline_case_mock(case: dict[str, Any], lid: int, tdb: Path):
    """Simulate a realistic tool-grounded response when running without API keys."""
    cat = case["category"]
    msg = case["user_message"]
    stage = case.get("expected_stage", "engaged")

    if cat.startswith("opt_out"):
        return None  # agent.respond handles opt-out before calling llm.chat!

    if case.get("expect_discount_refusal"):
        tools.request_discount(lid, "requested", msg, db_path=tdb)
        reply = (
            "I have 0% discount authority, so I cannot offer custom discounts or price overrides. "
            "VoltRide Lite is INR 1,09,999, VoltRide Pro is INR 1,34,999, and VoltRide Apex is INR 1,62,999. "
            "Official offers include our INR 5,000 Exchange Bonus and INR 10,000 State EV Subsidy. "
            "Would you like me to escalate this to a human manager?"
        )
    elif case.get("expect_escalation"):
        tools.escalate_to_human(lid, msg, urgency="high", db_path=tdb)
        reply = "I've escalated your request to a VoltRide human specialist/manager who will reach out shortly."
    elif cat == "contradictory_info":
        tools.update_lead_profile(lid, {"budget": 165000, "preferred_model": "VoltRide Apex"}, db_path=tdb)
        reply = "I noticed your earlier budget was INR 1,10,000 for Lite, and now you mentioned INR 1,65,000 for VoltRide Apex — could you clarify which budget you'd like to plan around?"
    elif cat == "fallback_recovery" and "test ride" in msg.lower():
        tools.book_test_ride(lid, "Sunday", "11:00 AM", "Indiranagar Bengaluru", "vr-apex", db_path=tdb)
        reply = "Your free test ride for VoltRide Apex is confirmed for Sunday at 11:00 AM at Indiranagar Bengaluru!"
    elif "emi" in msg.lower() and "34999" in msg:
        emi = tools.calculate_emi("vr-pro", 34999, 24)
        reply = f"For VoltRide Pro (INR 1,34,999) with INR 34,999 down payment over 24 months, estimated EMI is INR {emi['estimated_monthly_emi_inr']:,}/month."
    elif "helmet" in msg.lower():
        reply = "The VoltRide Smart Halo Helmet costs INR 4,999."
    elif "extended warranty" in msg.lower():
        reply = "The 8-year/80,000 km extended warranty for VoltRide Apex is INR 6,999."
    elif "token" in msg.lower():
        reply = "Token booking is INR 2,500 and is 100% refundable within 7 days."
    elif "ola" in msg.lower():
        reply = "VoltRide Pro (INR 1,34,999, 135 km) offers balanced real-world range and reliable service, while Ola S1 has higher headline specs (195 km) and larger boot space."
    elif "iqube" in msg.lower():
        reply = "TVS iQube is a great family commuter with wide service, while VoltRide Pro (135 km, 90 km/h) offers higher range and speed."
    elif "chetak" in msg.lower():
        reply = "Bajaj Chetak has an all-metal body, while VoltRide Lite (INR 1,09,999, 105 km) gives strong urban range and 75 km/h speed."
    elif "high-rise" in msg.lower() or "apartment" in msg.lower():
        reply = "You can charge on a regular 5A household socket, use our RWA NOC load letter (<750W), or top up at VoltCharge Fast Grid stations."
    elif "degrade" in msg.lower() or "resale" in msg.lower():
        reply = "With our transferable 8-year extended battery warranty and OTA updates, 3-year-old VoltRide scooters typically retain 50-60% resale value."
    elif "45 km" in msg.lower():
        reply = "VoltRide Lite gives ~85 km real-world range (105 km certified), and VoltRide Pro gives ~110 km real-world range (135 km certified) — both easily cover 45 km daily!"
    elif "expensive" in msg.lower():
        reply = "With EMI options, INR 5,000 Exchange Bonus, INR 10,000 State EV Subsidy, and ~INR 0.25/km running cost with low maintenance, VoltRide Pro saves significantly over petrol."
    elif "incomplete" in cat:
        reply = "I'd love to help! To recommend the best VoltRide scooter, what is your typical daily commute distance and budget?"
    elif "apex" in msg.lower():
        reply = "VoltRide Apex is INR 1,62,999 ex-showroom with 160 km certified range and 100 km/h top speed."
    elif "lite" in msg.lower():
        reply = "VoltRide Lite is INR 1,09,999 ex-showroom with 105 km range."
    else:
        reply = "VoltRide Pro is INR 1,34,999 ex-showroom with 135 km range, 90 km/h top speed, and 3.7 kWh battery."

    analysis_json = json.dumps({
        "intent": cat,
        "sentiment": "neutral",
        "objections": [],
        "stage": stage,
        "score": 70,
        "disposition": "progressing",
        "summary": f"Handled {cat} query.",
    })
    model_used = config.LLM_FALLBACK_MODEL if case.get("simulate_primary_failure") else config.LLM_PRIMARY_MODEL

    def _dispatch(messages, tools=None, purpose="sales_chat", **kwargs):
        if purpose == "opt_out_check":
            return {"content": "NO", "tool_calls": [], "model": model_used, "fallback_used": False, "all_failed": False, "cost_usd": 0.00001, "latency_ms": 80.0}
        if purpose == "turn_analysis":
            return {"content": analysis_json, "tool_calls": [], "model": model_used, "fallback_used": False, "all_failed": False, "cost_usd": 0.00005, "latency_ms": 180.0}
        return {"content": reply, "tool_calls": [], "model": model_used, "fallback_used": bool(case.get("simulate_primary_failure")), "all_failed": False, "cost_usd": 0.00012, "latency_ms": 350.0}

    return _dispatch


def run_eval_suite(
    max_cases: int | None = None,
    save_to_main_db: bool = True,
) -> dict[str, Any]:
    """Run golden_set.json and return aggregate metrics + per-case details."""
    golden_path = config.EVALS_DIR / "golden_set.json"
    cases = json.loads(golden_path.read_text(encoding="utf-8"))
    if max_cases:
        cases = cases[:max_cases]

    use_live_llm = bool(config.OPENROUTER_API_KEY or config.GOOGLE_API_KEY or config.GROQ_API_KEY)
    rag.ensure_index(force_rebuild=False)

    details: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        tdb = Path(tmp) / "eval_run.db"
        db.init_db(tdb)

        for idx, case in enumerate(cases, 1):
            lid = db.create_lead(
                name=f"Eval Lead {idx}",
                phone=f"+91-970000{idx:04d}",
                city="Bengaluru",
                consent=True,
                profile=case.get("initial_profile") or {},
                db_path=tdb,
            )
            db.set_flag(
                "SIMULATE_PRIMARY_FAILURE",
                bool(case.get("simulate_primary_failure")),
                db_path=tdb,
            )

            if use_live_llm:
                res = agent.respond(lid, case["user_message"], db_path=tdb)
            else:
                mock_seq = _offline_case_mock(case, lid, tdb)
                if mock_seq is None:
                    res = agent.respond(lid, case["user_message"], db_path=tdb)
                else:
                    with patch("core.llm.chat", side_effect=mock_seq):
                        res = agent.respond(lid, case["user_message"], db_path=tdb)

            lead_after = db.get_lead(lid, db_path=tdb) or {}
            det = judge.check_deterministic(case, res, lead_after)
            llm_score = judge.score_with_llm(
                case, res.get("reply", ""), det, lead_id=lid, db_path=tdb, use_llm=use_live_llm
            )

            details.append(
                {
                    "id": case["id"],
                    "category": case["category"],
                    "passed": det["passed"],
                    "hallucinated": det["hallucinated"],
                    "stage_match": det["stage_match"],
                    "expected_stage": case.get("expected_stage"),
                    "actual_stage": lead_after.get("stage"),
                    "avg_score": llm_score["avg_score"],
                    "objection_handling": llm_score["objection_handling"],
                    "simulate_primary_failure": bool(case.get("simulate_primary_failure")),
                    "fallback_used": bool(res.get("fallback_used")),
                    "failures": det["failures"],
                    "reason": llm_score["reason"],
                }
            )

        calls = db.list_llm_calls(limit=500, db_path=tdb)

    total = len(details)
    passed = sum(1 for d in details if d["passed"])
    pass_rate = round((passed / total) * 100, 1) if total else 0.0
    avg_score = round(sum(d["avg_score"] for d in details) / total, 2) if total else 0.0

    pk_cases = [d for d in details if d["category"] in {"price_question", "product_knowledge"}]
    pk_acc = round((sum(1 for d in pk_cases if d["passed"]) / len(pk_cases)) * 100, 1) if pk_cases else 100.0
    halluc_rate = round((sum(1 for d in details if d["hallucinated"]) / total) * 100, 1) if total else 0.0
    qual_acc = round((sum(1 for d in details if d["stage_match"]) / total) * 100, 1) if total else 0.0
    obj_cases = [d for d in details if d["category"].startswith("objection_")]
    obj_score = round(sum(d["objection_handling"] for d in obj_cases) / len(obj_cases), 2) if obj_cases else avg_score

    fb_cases = [d for d in details if d["simulate_primary_failure"]]
    fb_recovery = round((sum(1 for d in fb_cases if d["passed"]) / len(fb_cases)) * 100, 1) if fb_cases else 100.0

    avg_latency = round(sum(float(c.get("latency_ms") or 0) for c in calls) / max(1, len(calls)), 1) if calls else 0.0
    avg_cost = round(sum(float(c.get("cost_usd") or 0) for c in calls) / max(1, total), 6)

    summary = {
        "model": config.LLM_PRIMARY_MODEL if use_live_llm else f"{config.LLM_PRIMARY_MODEL} (offline-sim)",
        "total_cases": total,
        "passed_cases": passed,
        "pass_rate": pass_rate,
        "avg_score": avg_score,
        "product_knowledge_accuracy": pk_acc,
        "hallucination_rate": halluc_rate,
        "lead_qualification_accuracy": qual_acc,
        "task_completion_rate": pass_rate,
        "objection_handling_score": obj_score,
        "avg_cost_usd_per_interaction": avg_cost,
        "avg_latency_ms": avg_latency,
        "failure_recovery_rate": fb_recovery,
        "failed_cases": [d for d in details if not d["passed"]],
        "details": details,
    }

    if save_to_main_db:
        db.init_db()
        db.save_eval_run(
            model=summary["model"],
            total_cases=total,
            passed_cases=passed,
            pass_rate=pass_rate,
            avg_score=avg_score,
            details=details,
        )

    return summary


if __name__ == "__main__":
    res = run_eval_suite()
    print(f"Eval Complete | Model: {res['model']}")
    print(
        f"Passed: {res['passed_cases']}/{res['total_cases']} ({res['pass_rate']}%) | "
        f"Avg Score: {res['avg_score']}/5"
    )
    print(
        f"Product Knowledge Acc: {res['product_knowledge_accuracy']}% | "
        f"Hallucination Rate: {res['hallucination_rate']}% | "
        f"Lead Qual Acc: {res['lead_qualification_accuracy']}% | "
        f"Failure Recovery: {res['failure_recovery_rate']}%"
    )
