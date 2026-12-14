"""
Pytest suite for VoltRide catalog, EMI, profile conflict, discount, booking,
and opt-out tools.
"""

from core import db, tools


def test_catalog_and_price_tools():
    p = tools.get_price("vr-lite")
    assert p["price_inr"] == 109999
    d = tools.get_product_details("vr-apex")
    assert d["product"]["range_km"] == 160
    assert "error" in tools.get_price("non-existent-model")


def test_calculate_emi():
    res = tools.calculate_emi("vr-pro", down_payment=34999, tenure_months=24)
    assert res["loan_principal_inr"] == 100000
    assert res["estimated_monthly_emi_inr"] > 4000

    low_dp = tools.calculate_emi("vr-pro", down_payment=1000, tenure_months=24)
    assert "warning" in low_dp


def test_update_profile_conflict_and_bookings(tmp_path):
    tdb = tmp_path / "tools.db"
    db.init_db(tdb)
    lid = db.create_lead("Tool Tester", "+91-9123456789", city="Pune", db_path=tdb)

    u1 = tools.update_lead_profile(lid, {"budget": 115000}, db_path=tdb)
    assert "clarification_needed" not in u1

    u2 = tools.update_lead_profile(lid, {"budget": 160000}, db_path=tdb)
    assert u2["clarification_needed"] is True
    assert u2["conflicts"]["budget"]["previous"] == 115000
    assert u2["conflicts"]["budget"]["new"] == 160000

    disc = tools.request_discount(lid, "10%", "Festival ask", db_path=tdb)
    assert disc["approved"] is False
    assert disc["escalation_available"] is True

    tr = tools.book_test_ride(lid, "2026-12-20", "11:00 AM", "Baner EC", "vr-pro", db_path=tdb)
    assert tr["status"] == "confirmed"
    assert db.get_lead(lid, db_path=tdb)["stage"] == "test_ride_booked"

    esc = tools.escalate_to_human(lid, "Customer requested manager", urgency="high", db_path=tdb)
    assert esc["status"] == "open"
    assert db.get_lead(lid, db_path=tdb)["status"] == "escalated"

    opt = tools.record_opt_out(lid, db_path=tdb)
    assert opt["opted_out"] is True
    assert db.get_lead(lid, db_path=tdb)["opted_out"] == 1
