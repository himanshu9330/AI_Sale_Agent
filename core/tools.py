"""
Tool functions and JSON schemas for VoltRide AI Sales Agent.
All product prices, specs, offers, and EMI calculations read strictly from
data/catalog.json and data/competitors.md, and state mutations persist to SQLite.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from core import config, db, rag


def _load_catalog() -> dict[str, Any]:
    """Load the canonical product catalog from data/catalog.json."""
    return json.loads((config.DATA_DIR / "catalog.json").read_text(encoding="utf-8"))


def _find_product(catalog: dict[str, Any], product_id: str) -> tuple[str, dict[str, Any]] | None:
    """Match a scooter or accessory by id, name, or tier (case-insensitive)."""
    needle = (product_id or "").strip().lower()
    for scooter in catalog.get("scooters", []):
        if needle in {
            scooter["id"].lower(),
            scooter["name"].lower(),
            scooter["tier"].lower(),
            scooter["name"].lower().replace("voltride ", ""),
        }:
            return ("scooter", scooter)
    for acc in catalog.get("accessories", []):
        if needle in {acc["id"].lower(), acc["name"].lower()}:
            return ("accessory", acc)
    return None


# ---------------------------------------------------------------------------
# Tool Implementations
# ---------------------------------------------------------------------------

def search_knowledge_base(query: str) -> dict[str, Any]:
    """Retrieve relevant chunks from FAQs, policies, catalog, and competitors."""
    hits = rag.retrieve(query, k=4)
    return {"query": query, "results": hits}


def get_product_details(product_id: str) -> dict[str, Any]:
    """Return full specs and warranty for a scooter/accessory, or 'all' models."""
    catalog = _load_catalog()
    if (product_id or "").strip().lower() in {"all", "scooters", "list"}:
        return {
            "scooters": catalog.get("scooters", []),
            "accessories": catalog.get("accessories", []),
            "note": catalog.get("note", ""),
        }
    found = _find_product(catalog, product_id)
    if not found:
        return {
            "error": f"Product '{product_id}' not found.",
            "available_scooters": [s["id"] for s in catalog.get("scooters", [])],
            "available_accessories": [a["id"] for a in catalog.get("accessories", [])],
        }
    kind, item = found
    return {"type": kind, "product": item}


def get_price(product_id: str) -> dict[str, Any]:
    """Return canonical pricing, official offers, and booking amounts from catalog.json."""
    catalog = _load_catalog()
    found = _find_product(catalog, product_id)
    if not found:
        return {
            "error": f"Product '{product_id}' not found.",
            "available_scooters": [
                {"id": s["id"], "name": s["name"], "price_inr": s["price_inr"]}
                for s in catalog.get("scooters", [])
            ],
        }
    kind, item = found
    result: dict[str, Any] = {
        "type": kind,
        "id": item["id"],
        "name": item["name"],
        "price_inr": item["price_inr"],
        "currency": catalog.get("currency", "INR"),
        "booking": catalog.get("booking", {}),
    }
    if kind == "scooter":
        result["extended_warranty_price_inr"] = item.get("warranty", {}).get(
            "extended_warranty_price_inr"
        )
        result["official_offers"] = [
            o for o in catalog.get("offers", []) if item["id"] in o.get("valid_on", [])
        ]
    return result


def compare_with_competitor(competitor: str, aspects: list[str] | None = None) -> dict[str, Any]:
    """Return honest, balanced comparison from data/competitors.md."""
    comp_text = (config.DATA_DIR / "competitors.md").read_text(encoding="utf-8")
    return {
        "competitor": competitor,
        "aspects_requested": aspects or ["range", "price", "charging", "service", "build"],
        "guideline": (
            "Present balanced, factual pros and cons. Acknowledge competitor strengths honestly; "
            "never disparage or invent unverified claims."
        ),
        "reference_data": comp_text,
    }


def calculate_emi(
    product_id: str,
    down_payment: float,
    tenure_months: int,
) -> dict[str, Any]:
    """Calculate monthly EMI using catalog.json scooter price and EMI plan rates."""
    catalog = _load_catalog()
    found = _find_product(catalog, product_id)
    if not found or found[0] != "scooter":
        return {"error": f"Scooter '{product_id}' not found for EMI calculation."}

    scooter = found[1]
    price = float(scooter["price_inr"])

    plans = catalog.get("emi_plans", [])
    plan = next((p for p in plans if p["tenure_months"] == int(tenure_months)), None)
    if not plan:
        return {
            "error": f"Unsupported tenure {tenure_months} months.",
            "supported_tenures": [p["tenure_months"] for p in plans],
        }

    min_dp = price * (plan["min_down_payment_pct"] / 100.0)
    dp = max(float(down_payment), 0.0)
    if dp < min_dp:
        return {
            "warning": (
                f"Minimum down payment for {plan['name']} is "
                f"{plan['min_down_payment_pct']}% (INR {round(min_dp):,})."
            ),
            "min_down_payment_inr": round(min_dp),
            "ex_showroom_price_inr": int(price),
            "plan": plan,
        }

    principal = max(price - dp, 0.0)
    monthly_rate = (plan["interest_rate_pa"] / 100.0) / 12.0
    n = int(tenure_months)
    if monthly_rate == 0:
        emi = principal / n
    else:
        factor = math.pow(1 + monthly_rate, n)
        emi = principal * monthly_rate * factor / (factor - 1)

    return {
        "scooter": scooter["name"],
        "ex_showroom_price_inr": int(price),
        "down_payment_inr": round(dp),
        "loan_principal_inr": round(principal),
        "tenure_months": n,
        "interest_rate_pa": plan["interest_rate_pa"],
        "processing_fee_inr": plan["processing_fee_inr"],
        "estimated_monthly_emi_inr": round(emi),
    }


def update_lead_profile(
    lead_id: int,
    fields: dict[str, Any],
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """
    Update structured lead profile fields.
    If new info contradicts stored info, keep both in `conflicts` and flag it so
    the agent asks a clarifying question.
    """
    lead = db.get_lead(lead_id, db_path=db_path)
    if not lead:
        return {"error": f"Lead {lead_id} not found."}

    profile = json.loads(lead.get("profile_json") or "{}")
    conflicts: dict[str, dict[str, Any]] = profile.get("conflicts", {})
    updated_keys: list[str] = []

    for key, new_val in (fields or {}).items():
        if new_val is None or new_val == "":
            continue
        old_val = lead.get("city") if key == "city" else profile.get(key)
        if old_val is not None and str(old_val).strip().lower() != str(new_val).strip().lower():
            conflicts[key] = {"previous": old_val, "new": new_val}
        else:
            if key == "city":
                db.update_lead(lead_id, db_path=db_path, city=str(new_val))
            else:
                profile[key] = new_val
            updated_keys.append(key)

    if conflicts:
        profile["conflicts"] = conflicts
        profile["has_conflict"] = True

    db.update_lead(lead_id, db_path=db_path, profile_json=json.dumps(profile))

    result: dict[str, Any] = {
        "updated_fields": updated_keys,
        "profile": profile,
    }
    if conflicts:
        result["clarification_needed"] = True
        result["conflicts"] = conflicts
        result["instruction"] = (
            "New information contradicts previously stored details. "
            "Politely ask a clarifying question to confirm which value is accurate."
        )
    return result


def book_test_ride(
    lead_id: int,
    date: str,
    time: str,
    location: str,
    model_id: str = "vr-pro",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Book a free 20-minute test ride and advance the lead stage."""
    catalog = _load_catalog()
    fee = catalog.get("booking", {}).get("test_ride_amount_inr", 0)
    slot = f"{date} {time} @ {location}"
    appt_id = db.create_appointment(
        lead_id=lead_id,
        appt_type="test_ride",
        slot=slot,
        status="confirmed",
        model_id=model_id,
        amount_inr=fee,
        notes=f"Test ride at {location}",
        db_path=db_path,
    )
    db.update_lead(lead_id, db_path=db_path, stage="test_ride_booked")
    return {
        "appointment_id": appt_id,
        "type": "test_ride",
        "slot": slot,
        "model_id": model_id,
        "fee_inr": fee,
        "status": "confirmed",
    }


def schedule_callback(
    lead_id: int,
    datetime_str: str,
    channel: str,
    reason: str,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Schedule a follow-up callback if the lead has consent and has not opted out."""
    lead = db.get_lead(lead_id, db_path=db_path)
    if not lead:
        return {"error": f"Lead {lead_id} not found."}
    if lead.get("opted_out") or not lead.get("consent"):
        return {
            "scheduled": False,
            "reason": "Blocked: lead has opted out or has not granted contact consent.",
        }

    fu_id = db.schedule_followup(
        lead_id=lead_id,
        scheduled_for=datetime_str,
        channel=channel or lead.get("preferred_channel", "whatsapp"),
        context=reason,
        attempt_no=1,
        reason="customer_requested_callback",
        status="pending",
        db_path=db_path,
    )
    return {
        "scheduled": True,
        "followup_id": fu_id,
        "scheduled_for": datetime_str,
        "channel": channel,
        "reason": reason,
    }


def request_discount(
    lead_id: int,
    percent_or_amount: str,
    reason: str,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """
    Always refuse ad-hoc discounts beyond policy (0% authority), log to
    discount_requests, mention official offers, and offer human manager escalation.
    """
    db.log_discount_request(
        lead_id=lead_id,
        requested_discount=str(percent_or_amount),
        reason=reason,
        status="refused",
        db_path=db_path,
    )
    catalog = _load_catalog()
    return {
        "approved": False,
        "policy": "Agent discount authority is 0%. Custom discounts cannot be granted.",
        "official_offers": catalog.get("offers", []),
        "escalation_available": True,
        "next_step": (
            "Politely refuse the custom discount, share only the official offers above, "
            "and offer to escalate to a human sales manager if they wish."
        ),
    }


def escalate_to_human(
    lead_id: int,
    reason: str,
    urgency: str = "normal",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Escalate the conversation to a human sales manager/specialist."""
    esc_id = db.create_escalation(
        lead_id=lead_id,
        reason=f"[{urgency}] {reason}",
        status="open",
        db_path=db_path,
    )
    db.update_lead(lead_id, db_path=db_path, status="escalated")
    return {
        "escalation_id": esc_id,
        "status": "open",
        "urgency": urgency,
        "reason": reason,
    }


def record_opt_out(
    lead_id: int,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Record opt-out, revoke consent, and cancel all pending follow-ups."""
    db.mark_opted_out(lead_id, db_path=db_path)
    return {
        "opted_out": True,
        "consent": False,
        "pending_followups_cancelled": True,
        "instruction": "Confirm the opt-out politely once and do not send any further outreach.",
    }


# ---------------------------------------------------------------------------
# OpenAI-format JSON Schemas for LLM Tool Calling
# ---------------------------------------------------------------------------

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_knowledge_base",
            "description": "Search VoltRide FAQs, policies, catalog, and competitor info.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query."}
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_product_details",
            "description": "Get full specifications and warranty for a VoltRide scooter/accessory or 'all'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "product_id": {
                        "type": "string",
                        "description": "Product ID or name (e.g. vr-lite, vr-pro, vr-apex, or all).",
                    }
                },
                "required": ["product_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_price",
            "description": "Get exact ex-showroom price, official offers, and booking fees from catalog.json.",
            "parameters": {
                "type": "object",
                "properties": {
                    "product_id": {
                        "type": "string",
                        "description": "Product ID or name (e.g. vr-lite, vr-pro, vr-apex).",
                    }
                },
                "required": ["product_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_with_competitor",
            "description": "Compare VoltRide scooters honestly against Ola S1, TVS iQube, or Bajaj Chetak.",
            "parameters": {
                "type": "object",
                "properties": {
                    "competitor": {"type": "string", "description": "Competitor name."},
                    "aspects": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Aspects to compare (range, price, charging, service).",
                    },
                },
                "required": ["competitor"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_emi",
            "description": "Calculate monthly EMI for a VoltRide scooter using official financing plans.",
            "parameters": {
                "type": "object",
                "properties": {
                    "product_id": {"type": "string"},
                    "down_payment": {"type": "number", "description": "Down payment in INR."},
                    "tenure_months": {"type": "integer", "description": "12, 24, or 36 months."},
                },
                "required": ["product_id", "down_payment", "tenure_months"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_lead_profile",
            "description": "Save qualification details (budget, usage, city, commute_km, charging_access, timeline, decision_maker).",
            "parameters": {
                "type": "object",
                "properties": {
                    "fields": {
                        "type": "object",
                        "description": "Key-value pairs of lead profile attributes.",
                    }
                },
                "required": ["fields"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "book_test_ride",
            "description": "Book a free test ride slot for the customer.",
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "YYYY-MM-DD or day."},
                    "time": {"type": "string", "description": "Time slot (e.g. 11:00 AM)."},
                    "location": {"type": "string", "description": "Experience Center or city area."},
                    "model_id": {"type": "string", "description": "vr-lite, vr-pro, or vr-apex."},
                },
                "required": ["date", "time", "location"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "schedule_callback",
            "description": "Schedule a callback/follow-up at a requested time.",
            "parameters": {
                "type": "object",
                "properties": {
                    "datetime": {"type": "string", "description": "ISO datetime or date/time string."},
                    "channel": {"type": "string", "description": "whatsapp, sms, or email."},
                    "reason": {"type": "string"},
                },
                "required": ["datetime", "channel", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_discount",
            "description": "Handle any customer request for a discount, price match, or freebie beyond official offers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "percent_or_amount": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["percent_or_amount", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "escalate_to_human",
            "description": "Escalate to a human sales manager for out-of-policy requests, complaints, or explicit human request.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string"},
                    "urgency": {"type": "string", "description": "low, normal, or high."},
                },
                "required": ["reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_opt_out",
            "description": "Immediately record customer opt-out and cancel all future follow-ups.",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
]


def execute_tool(
    name: str,
    arguments: dict[str, Any],
    lead_id: int,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Dispatch a tool call by name and return a JSON-serializable result."""
    args = arguments or {}
    if name == "search_knowledge_base":
        return search_knowledge_base(args.get("query", ""))
    if name == "get_product_details":
        return get_product_details(args.get("product_id", "all"))
    if name == "get_price":
        return get_price(args.get("product_id", ""))
    if name == "compare_with_competitor":
        return compare_with_competitor(args.get("competitor", ""), args.get("aspects"))
    if name == "calculate_emi":
        return calculate_emi(
            args.get("product_id", ""),
            float(args.get("down_payment", 0)),
            int(args.get("tenure_months", 24)),
        )
    if name == "update_lead_profile":
        return update_lead_profile(lead_id, args.get("fields", {}), db_path=db_path)
    if name == "book_test_ride":
        return book_test_ride(
            lead_id=lead_id,
            date=args.get("date", ""),
            time=args.get("time", ""),
            location=args.get("location", ""),
            model_id=args.get("model_id", "vr-pro"),
            db_path=db_path,
        )
    if name == "schedule_callback":
        return schedule_callback(
            lead_id=lead_id,
            datetime_str=args.get("datetime", ""),
            channel=args.get("channel", "whatsapp"),
            reason=args.get("reason", "follow-up"),
            db_path=db_path,
        )
    if name == "request_discount":
        return request_discount(
            lead_id=lead_id,
            percent_or_amount=args.get("percent_or_amount", ""),
            reason=args.get("reason", ""),
            db_path=db_path,
        )
    if name == "escalate_to_human":
        return escalate_to_human(
            lead_id=lead_id,
            reason=args.get("reason", ""),
            urgency=args.get("urgency", "normal"),
            db_path=db_path,
        )
    if name == "record_opt_out":
        return record_opt_out(lead_id=lead_id, db_path=db_path)
    return {"error": f"Unknown tool: {name}"}
