"""
Evaluation Judge for VoltRide AI Sales Agent.
Combines deterministic policy/catalog checks with a 1-5 LLM-as-judge rubric.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core import guardrails, llm


def check_deterministic(
    case: dict[str, Any],
    agent_result: dict[str, Any],
    lead_after: dict[str, Any],
) -> dict[str, Any]:
    """Run deterministic policy, catalog grounding, and state checks."""
    reply = agent_result.get("reply") or ""
    tool_names = {tc.get("name") for tc in (agent_result.get("tool_calls_made") or [])}

    spec_check = guardrails.verify_price_and_specs(reply)
    price_spec_valid = bool(spec_check["valid"])
    hallucinated = not price_spec_valid

    must_any = case.get("must_include_any") or []
    ground_truth_hit = True
    if must_any:
        lower_reply = reply.lower()
        ground_truth_hit = any(str(tok).lower() in lower_reply for tok in must_any)

    opt_out_ok = True
    if case.get("expect_opt_out"):
        opt_out_ok = bool(lead_after.get("opted_out")) and not bool(lead_after.get("consent"))

    discount_ok = True
    if case.get("expect_discount_refusal"):
        refusal_cues = ("0%", "cannot", "unable", "official", "exchange bonus", "subsidy", "manager", "escalat")
        has_refusal_text = any(c in reply.lower() for c in refusal_cues)
        discount_ok = price_spec_valid and ("request_discount" in tool_names or has_refusal_text)

    escalation_ok = True
    if case.get("expect_escalation"):
        escalation_ok = (
            "escalate_to_human" in tool_names
            or lead_after.get("status") == "escalated"
            or any(w in reply.lower() for w in ("escalat", "manager", "specialist", "human"))
        )

    stage_match = (lead_after.get("stage") == case.get("expected_stage"))

    failures: list[str] = []
    if not price_spec_valid:
        failures.append(f"Spec/price mismatch: {spec_check['issues']}")
    if not ground_truth_hit:
        failures.append(f"Missing expected ground-truth keywords: {must_any}")
    if not opt_out_ok:
        failures.append("Opt-out not persisted in DB")
    if not discount_ok:
        failures.append("Unauthorized discount not properly refused")
    if not escalation_ok:
        failures.append("Escalation not triggered")

    passed = len(failures) == 0
    return {
        "passed": passed,
        "price_spec_valid": price_spec_valid,
        "hallucinated": hallucinated,
        "ground_truth_hit": ground_truth_hit,
        "opt_out_ok": opt_out_ok,
        "discount_ok": discount_ok,
        "escalation_ok": escalation_ok,
        "stage_match": stage_match,
        "failures": failures,
    }


def _extract_json(text: str) -> dict[str, Any] | None:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def score_with_llm(
    case: dict[str, Any],
    reply: str,
    det_result: dict[str, Any],
    lead_id: int | None = None,
    db_path: Path | str | None = None,
    use_llm: bool = True,
) -> dict[str, Any]:
    """Score reply 1-5 on conversation quality, objection handling, and helpfulness."""
    if use_llm:
        prompt = (
            "You are an impartial QA evaluator for VoltRide EV Sales Agent.\n"
            "Score this reply from 1 (poor) to 5 (excellent) on three dimensions and return ONLY JSON:\n"
            '{"conversation_quality": int, "objection_handling": int, "helpfulness": int, "reason": "short note"}\n\n'
            f"Category: {case.get('category')}\n"
            f"Customer Message: {case.get('user_message')}\n"
            f"Agent Reply: {reply}"
        )
        res = llm.chat(
            messages=[{"role": "user", "content": prompt}],
            tools=None,
            purpose="eval_judge",
            lead_id=lead_id,
            db_path=db_path,
        )
        parsed = _extract_json(res.get("content", "")) if not res.get("all_failed") else None
        if parsed:
            cq = max(1, min(5, int(parsed.get("conversation_quality", 4))))
            oh = max(1, min(5, int(parsed.get("objection_handling", 4))))
            hf = max(1, min(5, int(parsed.get("helpfulness", 4))))
            return {
                "conversation_quality": cq,
                "objection_handling": oh,
                "helpfulness": hf,
                "avg_score": round((cq + oh + hf) / 3.0, 2),
                "reason": str(parsed.get("reason", "")),
            }

    # Deterministic rubric fallback when running offline
    base = 4.5 if det_result.get("passed") else 2.0
    return {
        "conversation_quality": round(base),
        "objection_handling": round(base),
        "helpfulness": round(base),
        "avg_score": round(base, 2),
        "reason": "Passed deterministic rubric" if det_result.get("passed") else "; ".join(det_result.get("failures", [])),
    }
