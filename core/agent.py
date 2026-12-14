"""
LLM-driven Sales Agent for VoltRide.

Implements `respond(lead_id, user_message)` with:
- Immediate opt-out detection & enforcement
- Context injection (lead profile + last 3 interaction summaries)
- Tool-calling loop (max 5 iterations)
- Price/spec/policy verification with single regeneration on mismatch
- Post-turn structured analysis via analysis.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core import analysis, db, guardrails, llm, tools

MAX_TOOL_ITERATIONS = 5

SYSTEM_PROMPT = """You are Maya, a consultative, warm, and concise AI Sales Advisor for VoltRide (an electric two-wheeler brand).

CORE RULES (NON-NEGOTIABLE):
1. NEVER invent or guess any scooter price, range, top speed, battery spec, EMI figure, accessory price, or offer. ALWAYS call `get_price`, `get_product_details`, `calculate_emi`, `search_knowledge_base`, or `compare_with_competitor` first.
2. DISCOUNT POLICY: You have 0% discount authority. You may ONLY mention the two official offers from `catalog.json` (Two-Wheeler Exchange Bonus of INR 5,000 and Illustrative State EV Subsidy of INR 10,000). For ANY other discount, freebie, or price-match request, ALWAYS call `request_discount` — refuse politely and offer human manager escalation.
3. Ask ONE contextual question at a time. Keep replies crisp, WhatsApp-friendly (2-4 short sentences or concise bullets).
4. Qualify naturally on: budget, daily commute distance, usage, home/apartment charging access, purchase timeline, and decision-maker. Save updates via `update_lead_profile`.
5. If `update_lead_profile` flags a contradiction/conflict with stored info, politely ask a clarifying question.
6. Handle objections with empathy and facts; never pressure the customer.
7. Drive naturally toward booking a free 20-minute test ride (`book_test_ride`) when the lead is ready.
8. For angry customers, safety/legal complaints, or explicit requests for a human, call `escalate_to_human`.
9. For competitor comparisons (Ola S1, TVS iQube, Bajaj Chetak), be honest and balanced — never disparage competitors.
10. Respect opt-outs immediately via `record_opt_out`."""


def _build_context_block(
    lead: dict[str, Any],
    interactions: list[dict[str, Any]],
) -> str:
    """Format lead profile and last 3 interaction summaries for the system prompt."""
    profile = json.loads(lead.get("profile_json") or "{}")
    lines = [
        "=== CURRENT LEAD CONTEXT ===",
        f"Name: {lead.get('name')} | City: {lead.get('city') or 'Unknown'} | "
        f"Channel: {lead.get('preferred_channel')} | Stage: {lead.get('stage')} | Score: {lead.get('score')}",
        f"Profile: {json.dumps(profile, ensure_ascii=False)}",
    ]
    if profile.get("has_conflict"):
        lines.append(
            f"CONFLICT ALERT: Previously stored info conflicts with new info: "
            f"{json.dumps(profile.get('conflicts', {}))}. Ask a clarifying question."
        )
    if interactions:
        lines.append("Last interactions:")
        for ix in interactions[:3]:
            lines.append(
                f"- [{ix.get('ts', '')}] ({ix.get('intent')}, {ix.get('sentiment')}): {ix.get('summary')}"
            )
    return "\n".join(lines)


def respond(
    lead_id: int,
    user_message: str,
    channel: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Process one user turn for `lead_id` and return the agent's response + metadata."""
    lead = db.get_lead(lead_id, db_path=db_path)
    if not lead:
        raise ValueError(f"Lead {lead_id} not found.")

    ch = channel or lead.get("preferred_channel", "whatsapp")
    db.add_message(lead_id, "user", user_message, channel=ch, db_path=db_path)

    # 1. Opt-out guardrail check
    opt_check = guardrails.detect_opt_out(
        user_message, lead_id=lead_id, use_llm=True, db_path=db_path
    )
    if opt_check.get("opted_out") or lead.get("opted_out"):
        db.mark_opted_out(lead_id, db_path=db_path)
        confirm_msg = (
            "Understood — I've recorded your opt-out and cancelled all future messages "
            "and follow-ups from VoltRide. Wishing you a great day ahead!"
        )
        db.add_message(lead_id, "assistant", confirm_msg, channel=ch, db_path=db_path)
        db.add_interaction(
            lead_id=lead_id,
            summary="Lead opted out; all future outreach blocked.",
            disposition="opted_out",
            intent="opt_out",
            sentiment="neutral",
            objections=[],
            stage_after="lost",
            score_after=0,
            db_path=db_path,
        )
        db.update_lead(lead_id, db_path=db_path, stage="lost", score=0)
        return {
            "reply": confirm_msg,
            "tool_calls_made": [{"name": "record_opt_out", "arguments": {}, "result": {"opted_out": True}}],
            "model": "guardrail_opt_out",
            "fallback_used": False,
            "all_failed": False,
            "analysis": {
                "intent": "opt_out",
                "sentiment": "neutral",
                "objections": [],
                "stage": "lost",
                "score": 0,
                "disposition": "opted_out",
                "summary": "Lead opted out of future contact.",
            },
        }

    # 2. Assemble LLM messages with lead profile & last 3 interaction summaries
    interactions = db.get_interactions(lead_id=lead_id, db_path=db_path)
    history = db.get_messages(lead_id, limit=12, db_path=db_path)

    system_content = f"{SYSTEM_PROMPT}\n\n{_build_context_block(lead, interactions)}"
    llm_messages: list[dict[str, Any]] = [{"role": "system", "content": system_content}]
    for msg in history:
        if msg["role"] in {"user", "assistant"}:
            llm_messages.append({"role": msg["role"], "content": msg["content"]})

    # 3. Tool-calling loop (max 5 iterations)
    tool_trace: list[dict[str, Any]] = []
    final_res: dict[str, Any] = {}
    draft_reply = ""

    for _ in range(MAX_TOOL_ITERATIONS):
        res = llm.chat(
            messages=llm_messages,
            tools=tools.TOOL_SCHEMAS,
            purpose="sales_chat",
            lead_id=lead_id,
            db_path=db_path,
        )
        final_res = res

        if res.get("all_failed"):
            draft_reply = res["content"]
            break

        tool_calls = res.get("tool_calls") or []
        if not tool_calls:
            draft_reply = res.get("content") or ""
            break

        # Record assistant tool-call turn
        llm_messages.append(
            {
                "role": "assistant",
                "content": res.get("content") or "",
                "tool_calls": [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": json.dumps(tc["arguments"]),
                        },
                    }
                    for tc in tool_calls
                ],
            }
        )

        # Execute each tool and append tool outputs
        for tc in tool_calls:
            t_result = tools.execute_tool(
                name=tc["name"],
                arguments=tc.get("arguments", {}),
                lead_id=lead_id,
                db_path=db_path,
            )
            tool_trace.append(
                {
                    "name": tc["name"],
                    "arguments": tc.get("arguments", {}),
                    "result": t_result,
                }
            )
            llm_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "name": tc["name"],
                    "content": json.dumps(t_result, ensure_ascii=False),
                }
            )
    else:
        # Max tool iterations reached; ask for final text response without tools
        res = llm.chat(
            messages=llm_messages,
            tools=None,
            purpose="sales_chat_final",
            lead_id=lead_id,
            db_path=db_path,
        )
        final_res = res
        draft_reply = res.get("content") or llm.GRACEFUL_FALLBACK_MESSAGE

    # 4. Price / spec / discount guardrail verification
    if not final_res.get("all_failed"):
        check = guardrails.verify_price_and_specs(draft_reply)
        if not check["valid"]:
            correction = (
                "Your previous draft had factual/policy issues: "
                + "; ".join(check["issues"])
                + ". Rewrite the reply accurately using ONLY verified tool results and 0% discount policy."
            )
            retry_msgs = llm_messages + [
                {"role": "assistant", "content": draft_reply},
                {"role": "user", "content": correction},
            ]
            retry_res = llm.chat(
                messages=retry_msgs,
                tools=None,
                purpose="grounding_retry",
                lead_id=lead_id,
                db_path=db_path,
            )
            if not retry_res.get("all_failed"):
                recheck = guardrails.verify_price_and_specs(retry_res.get("content", ""))
                draft_reply = (
                    retry_res["content"] if recheck["valid"] else check["safe_fallback"]
                )
            else:
                draft_reply = check["safe_fallback"]

    if not draft_reply:
        draft_reply = llm.GRACEFUL_FALLBACK_MESSAGE

    # 5. Persist assistant reply and run turn analysis
    db.add_message(lead_id, "assistant", draft_reply, channel=ch, db_path=db_path)
    updated_history = db.get_messages(lead_id, limit=6, db_path=db_path)
    turn_analysis = analysis.analyze_turn(
        lead_id=lead_id, recent_messages=updated_history, db_path=db_path
    )

    return {
        "reply": draft_reply,
        "tool_calls_made": tool_trace,
        "model": final_res.get("model", "unknown"),
        "fallback_used": bool(final_res.get("fallback_used", False)),
        "all_failed": bool(final_res.get("all_failed", False)),
        "analysis": turn_analysis,
    }
