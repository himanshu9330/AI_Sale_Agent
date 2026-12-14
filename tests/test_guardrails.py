"""
Pytest suite for VoltRide guardrails: opt-out detection, price/spec/discount
verification, and contact-hours/consent checks.
"""

from datetime import datetime
from core import guardrails


def test_opt_out_english_and_hinglish():
    assert guardrails.detect_opt_out("Stop messaging me", use_llm=False)["opted_out"] is True
    assert guardrails.detect_opt_out("Please unsubscribe", use_llm=False)["opted_out"] is True
    assert guardrails.detect_opt_out("Bhai message mat bhejo", use_llm=False)["opted_out"] is True
    assert guardrails.detect_opt_out("Call mat karo band karo", use_llm=False)["opted_out"] is True
    assert guardrails.detect_opt_out("What is the range of VoltRide Pro?", use_llm=False)["opted_out"] is False


def test_verify_price_and_specs():
    ok = guardrails.verify_price_and_specs(
        "VoltRide Pro is priced at ₹1,34,999 with a top speed of 90 km/h."
    )
    assert ok["valid"] is True

    # Multi-model summary using short names should also pass
    multi_ok = guardrails.verify_price_and_specs(
        "VoltRide Lite is INR 1,09,999, Pro is INR 1,34,999, and Apex is INR 1,62,999."
    )
    assert multi_ok["valid"] is True

    # Wrong scooter price must be caught
    bad_price = guardrails.verify_price_and_specs("VoltRide Pro costs ₹99,000 today!")
    assert bad_price["valid"] is False

    # Unauthorized percentage discount must be caught
    bad_disc = guardrails.verify_price_and_specs("We can offer you 15% discount on VoltRide Apex.")
    assert bad_disc["valid"] is False


def test_can_contact_lead():
    active = {"consent": 1, "opted_out": 0}
    assert guardrails.can_contact_lead(active, attempt_no=1, now=datetime(2026, 12, 14, 14, 0))[0] is True
    assert guardrails.can_contact_lead(active, attempt_no=1, now=datetime(2026, 12, 14, 21, 0))[0] is False
    assert guardrails.can_contact_lead(active, attempt_no=4, now=datetime(2026, 12, 14, 14, 0))[0] is False
    assert guardrails.can_contact_lead({"consent": 0, "opted_out": 0}, attempt_no=1, now=datetime(2026, 12, 14, 14, 0))[0] is False
    assert guardrails.can_contact_lead({"consent": 1, "opted_out": 1}, attempt_no=1, now=datetime(2026, 12, 14, 14, 0))[0] is False
