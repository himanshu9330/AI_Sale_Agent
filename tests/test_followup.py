"""
Pytest suite for VoltRide follow-up hard rules and simulated clock.
"""

import json
from datetime import datetime
from unittest.mock import patch

from core import db, followup


def _mock_llm_responses():
    plan_json = json.dumps(
        {
            "should_follow_up": True,
            "when": "now",
            "channel": "sms",
            "message_context": "Check in on test ride interest.",
            "reason": "proactive_nudge",
            "escalate_to_human": False,
            "give_up": False,
        }
    )
    return [
        {"content": plan_json, "tool_calls": [], "all_failed": False},
        {
            "content": "Hi! VoltRide Pro is INR 1,34,999 with 135 km range. Would you like a free test ride?",
            "tool_calls": [],
            "all_failed": False,
        },
    ]


def test_skip_opted_out_and_no_consent(tmp_path):
    tdb = tmp_path / "fu1.db"
    db.init_db(tdb)
    lid_opt = db.create_lead("Opted Out", "+91-9000000101", consent=True, db_path=tdb)
    db.mark_opted_out(lid_opt, db_path=tdb)
    lid_noc = db.create_lead("No Consent", "+91-9000000102", consent=False, db_path=tdb)

    now = datetime(2026, 12, 14, 14, 0)
    res = followup.plan_followups(now=now, db_path=tdb)
    assert len(res["sent"]) == 0
    assert len(res["skipped"]) == 2


def test_skip_converted_and_lost(tmp_path):
    tdb = tmp_path / "fu2.db"
    db.init_db(tdb)
    l1 = db.create_lead("Converted", "+91-9000000103", consent=True, db_path=tdb)
    db.update_lead(l1, db_path=tdb, status="converted", stage="converted")
    l2 = db.create_lead("Lost", "+91-9000000104", consent=True, db_path=tdb)
    db.update_lead(l2, db_path=tdb, status="lost", stage="lost")

    now = datetime(2026, 12, 14, 14, 0)
    res = followup.plan_followups(now=now, db_path=tdb)
    assert len(res["sent"]) == 0
    assert len(res["skipped"]) == 2


def test_skip_outside_contact_hours(tmp_path):
    tdb = tmp_path / "fu3.db"
    db.init_db(tdb)
    db.create_lead("Active Lead", "+91-9000000105", consent=True, db_path=tdb)

    res_night = followup.plan_followups(now=datetime(2026, 12, 14, 21, 0), db_path=tdb)
    res_early = followup.plan_followups(now=datetime(2026, 12, 14, 7, 30), db_path=tdb)
    assert len(res_night["sent"]) == 0
    assert res_night["skipped"][0]["reason"] == "outside_contact_hours"
    assert len(res_early["sent"]) == 0
    assert res_early["skipped"][0]["reason"] == "outside_contact_hours"


def test_24h_gap_and_max_3_attempts(tmp_path):
    tdb = tmp_path / "fu4.db"
    db.init_db(tdb)
    lid = db.create_lead(
        "Eligible Lead", "+91-9000000106", preferred_channel="sms", consent=True, db_path=tdb
    )

    t1 = datetime(2026, 12, 14, 11, 0)
    with patch("core.llm.chat", side_effect=_mock_llm_responses()):
        r1 = followup.plan_followups(now=t1, db_path=tdb)
    assert len(r1["sent"]) == 1
    assert r1["sent"][0]["channel"] == "sms"
    assert len(db.get_messages(lid, db_path=tdb)) == 1

    # 12 hours later -> blocked by 24h cooldown
    t_too_soon = datetime(2026, 12, 14, 23, 0)
    # 12 hours later during day (e.g. 10 hours later at 19:00? 11:00 + 8h = 19:00)
    t_same_day = datetime(2026, 12, 14, 19, 0)
    r_cool = followup.plan_followups(now=t_same_day, db_path=tdb)
    assert len(r_cool["sent"]) == 0
    assert r_cool["skipped"][0]["reason"] == "cooldown_24h"

    # Attempt 2 (25h later)
    t2 = datetime(2026, 12, 15, 12, 0)
    with patch("core.llm.chat", side_effect=_mock_llm_responses()):
        r2 = followup.plan_followups(now=t2, db_path=tdb)
    assert len(r2["sent"]) == 1

    # Attempt 3 (25h later)
    t3 = datetime(2026, 12, 16, 13, 0)
    with patch("core.llm.chat", side_effect=_mock_llm_responses()):
        r3 = followup.plan_followups(now=t3, db_path=tdb)
    assert len(r3["sent"]) == 1

    # Attempt 4 (25h later) -> max 3 reached, marked lost (no_response)
    t4 = datetime(2026, 12, 17, 14, 0)
    r4 = followup.plan_followups(now=t4, db_path=tdb)
    assert len(r4["marked_lost"]) == 1
    assert r4["marked_lost"][0]["reason"] == "no_response"
    assert db.get_lead(lid, db_path=tdb)["status"] == "lost"


def test_simulated_clock(tmp_path):
    tdb = tmp_path / "clock.db"
    db.init_db(tdb)
    t0 = followup.get_simulated_now(db_path=tdb)
    t1 = followup.advance_simulated_time(24, db_path=tdb)
    assert (t1 - t0).total_seconds() >= 23.9 * 3600
    t2 = followup.reset_simulated_time(db_path=tdb)
    assert abs((t2 - datetime.now()).total_seconds()) < 5
