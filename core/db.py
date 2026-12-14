"""
SQLite database schema, connection helpers, CRUD operations, and seed loader
for the VoltRide AI Sales Agent.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from core.config import DATA_DIR, DB_PATH


def _utc_now() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def get_connection(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with Row factory and foreign keys, closing on exit."""
    target = Path(db_path) if db_path else DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT UNIQUE NOT NULL,
    city TEXT,
    source TEXT,
    preferred_channel TEXT DEFAULT 'whatsapp',
    consent INTEGER DEFAULT 1,
    opted_out INTEGER DEFAULT 0,
    status TEXT DEFAULT 'active',
    stage TEXT DEFAULT 'new',
    score INTEGER DEFAULT 50,
    profile_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    ts TEXT NOT NULL,
    channel TEXT DEFAULT 'whatsapp',
    FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL,
    summary TEXT,
    disposition TEXT,
    intent TEXT,
    sentiment TEXT,
    objections_json TEXT DEFAULT '[]',
    stage_after TEXT,
    score_after INTEGER,
    ts TEXT NOT NULL,
    FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS followups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL,
    scheduled_for TEXT NOT NULL,
    channel TEXT DEFAULT 'whatsapp',
    context TEXT,
    status TEXT DEFAULT 'pending',
    attempt_no INTEGER DEFAULT 1,
    reason TEXT,
    FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL,
    type TEXT NOT NULL,
    slot TEXT NOT NULL,
    status TEXT DEFAULT 'confirmed',
    model_id TEXT,
    amount_inr INTEGER DEFAULT 0,
    notes TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS discount_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL,
    requested_discount TEXT,
    reason TEXT,
    status TEXT DEFAULT 'refused',
    ts TEXT NOT NULL,
    FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS escalations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    status TEXT DEFAULT 'open',
    ts TEXT NOT NULL,
    FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS llm_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    lead_id INTEGER,
    purpose TEXT NOT NULL,
    model TEXT NOT NULL,
    latency_ms REAL DEFAULT 0.0,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    cost_usd REAL DEFAULT 0.0,
    success INTEGER NOT NULL,
    error TEXT
);

CREATE TABLE IF NOT EXISTS eval_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    model TEXT NOT NULL,
    total_cases INTEGER NOT NULL,
    passed_cases INTEGER NOT NULL,
    pass_rate REAL NOT NULL,
    avg_score REAL DEFAULT 0.0,
    details_json TEXT DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def init_db(db_path: Path | str | None = None) -> None:
    """Create all SQLite tables if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()


def seed_leads(
    csv_path: Path | str | None = None,
    db_path: Path | str | None = None,
) -> int:
    """Seed synthetic leads from CSV if not already present. Returns count inserted."""
    init_db(db_path)
    source_csv = Path(csv_path) if csv_path else DATA_DIR / "leads_seed.csv"
    if not source_csv.exists():
        raise FileNotFoundError(f"Seed CSV not found: {source_csv}")

    inserted = 0
    with get_connection(db_path) as conn, source_csv.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            phone = row["phone"].strip()
            existing = conn.execute(
                "SELECT id FROM leads WHERE phone = ?", (phone,)
            ).fetchone()
            if existing:
                continue

            consent = row.get("consent", "true").strip().lower() == "true"
            opted_out = row.get("opted_out", "false").strip().lower() == "true"
            if opted_out:
                consent = False
                status = "opted_out"
                stage = "closed_lost"
                score = 0
            elif not consent:
                status = "no_consent"
                stage = "new"
                score = 30
            else:
                status = "active"
                stage = "new"
                score = 50

            profile = {
                "budget_hint": int(row["budget_hint"]) if row.get("budget_hint") else None,
                "language_pref": row.get("language_pref", "en").strip(),
                "notes": row.get("notes", "").strip(),
            }

            conn.execute(
                """
                INSERT INTO leads (
                    name, phone, city, source, preferred_channel,
                    consent, opted_out, status, stage, score, profile_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["name"].strip(),
                    phone,
                    row.get("city", "").strip(),
                    row.get("source", "").strip(),
                    row.get("preferred_channel", "whatsapp").strip().lower(),
                    1 if consent else 0,
                    1 if opted_out else 0,
                    status,
                    stage,
                    score,
                    json.dumps(profile),
                    _utc_now(),
                ),
            )
            inserted += 1
        conn.commit()
    return inserted


# ---------------------------------------------------------------------------
# Lead helpers
# ---------------------------------------------------------------------------

def list_leads(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Return all leads ordered by id ascending."""
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM leads ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]


def get_lead(lead_id: int, db_path: Path | str | None = None) -> dict[str, Any] | None:
    """Fetch a single lead by ID."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return dict(row) if row else None


def create_lead(
    name: str,
    phone: str,
    city: str = "",
    source: str = "manual",
    preferred_channel: str = "whatsapp",
    consent: bool = True,
    profile: dict[str, Any] | None = None,
    db_path: Path | str | None = None,
) -> int:
    """Insert a new lead and return its ID."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO leads (
                name, phone, city, source, preferred_channel,
                consent, opted_out, status, stage, score, profile_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, 'new', 50, ?, ?)
            """,
            (
                name,
                phone,
                city,
                source,
                preferred_channel,
                1 if consent else 0,
                "active" if consent else "no_consent",
                json.dumps(profile or {}),
                _utc_now(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def update_lead(
    lead_id: int,
    db_path: Path | str | None = None,
    **fields: Any,
) -> None:
    """Update allowed lead columns by ID."""
    allowed = {
        "name", "city", "source", "preferred_channel", "consent",
        "opted_out", "status", "stage", "score", "profile_json",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return
    assignments = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [lead_id]
    with get_connection(db_path) as conn:
        conn.execute(f"UPDATE leads SET {assignments} WHERE id = ?", values)
        conn.commit()


def mark_opted_out(lead_id: int, db_path: Path | str | None = None) -> None:
    """Record lead opt-out, revoke consent, and cancel pending follow-ups."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE leads
            SET opted_out = 1, consent = 0, status = 'opted_out'
            WHERE id = ?
            """,
            (lead_id,),
        )
        conn.execute(
            """
            UPDATE followups
            SET status = 'cancelled', reason = 'lead_opted_out'
            WHERE lead_id = ? AND status = 'pending'
            """,
            (lead_id,),
        )
        conn.commit()


# ---------------------------------------------------------------------------
# Messages & Interactions
# ---------------------------------------------------------------------------

def add_message(
    lead_id: int,
    role: str,
    content: str,
    channel: str = "whatsapp",
    db_path: Path | str | None = None,
) -> int:
    """Append a conversation message."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO messages (lead_id, role, content, ts, channel)
            VALUES (?, ?, ?, ?, ?)
            """,
            (lead_id, role, content, _utc_now(), channel),
        )
        conn.commit()
        return int(cur.lastrowid)


def get_messages(
    lead_id: int,
    limit: int = 50,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return recent messages for a lead in chronological order."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT * FROM messages WHERE lead_id = ? ORDER BY id DESC LIMIT ?
            ) ORDER BY id ASC
            """,
            (lead_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def add_interaction(
    lead_id: int,
    summary: str,
    disposition: str,
    intent: str,
    sentiment: str,
    objections: list[str] | None = None,
    stage_after: str | None = None,
    score_after: int | None = None,
    db_path: Path | str | None = None,
) -> int:
    """Log a structured interaction analysis record."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO interactions (
                lead_id, summary, disposition, intent, sentiment,
                objections_json, stage_after, score_after, ts
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                summary,
                disposition,
                intent,
                sentiment,
                json.dumps(objections or []),
                stage_after,
                score_after,
                _utc_now(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def get_interactions(
    lead_id: int | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Fetch interactions, optionally filtered by lead_id."""
    with get_connection(db_path) as conn:
        if lead_id is not None:
            rows = conn.execute(
                "SELECT * FROM interactions WHERE lead_id = ? ORDER BY id DESC",
                (lead_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM interactions ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Follow-ups
# ---------------------------------------------------------------------------

def schedule_followup(
    lead_id: int,
    scheduled_for: str,
    channel: str,
    context: str,
    attempt_no: int = 1,
    reason: str = "",
    status: str = "pending",
    db_path: Path | str | None = None,
) -> int:
    """Insert a scheduled follow-up record."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO followups (
                lead_id, scheduled_for, channel, context, status, attempt_no, reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (lead_id, scheduled_for, channel, context, status, attempt_no, reason),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_followups(
    status: str | None = None,
    lead_id: int | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """List follow-ups with optional status and lead_id filters."""
    clauses = []
    params: list[Any] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if lead_id is not None:
        clauses.append("lead_id = ?")
        params.append(lead_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM followups {where} ORDER BY scheduled_for ASC, id ASC",
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def update_followup_status(
    followup_id: int,
    status: str,
    reason: str | None = None,
    db_path: Path | str | None = None,
) -> None:
    """Update a follow-up's status and optional reason."""
    with get_connection(db_path) as conn:
        if reason is not None:
            conn.execute(
                "UPDATE followups SET status = ?, reason = ? WHERE id = ?",
                (status, reason, followup_id),
            )
        else:
            conn.execute(
                "UPDATE followups SET status = ? WHERE id = ?",
                (status, followup_id),
            )
        conn.commit()


# ---------------------------------------------------------------------------
# Appointments, Discounts, Escalations
# ---------------------------------------------------------------------------

def create_appointment(
    lead_id: int,
    appt_type: str,
    slot: str,
    status: str = "confirmed",
    model_id: str | None = None,
    amount_inr: int = 0,
    notes: str = "",
    db_path: Path | str | None = None,
) -> int:
    """Create a test ride or token booking appointment."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO appointments (
                lead_id, type, slot, status, model_id, amount_inr, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (lead_id, appt_type, slot, status, model_id, amount_inr, notes, _utc_now()),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_appointments(
    lead_id: int | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return appointments, optionally filtered by lead_id."""
    with get_connection(db_path) as conn:
        if lead_id is not None:
            rows = conn.execute(
                "SELECT * FROM appointments WHERE lead_id = ? ORDER BY id DESC",
                (lead_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM appointments ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def log_discount_request(
    lead_id: int,
    requested_discount: str,
    reason: str,
    status: str = "refused",
    db_path: Path | str | None = None,
) -> int:
    """Record a customer discount request."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO discount_requests (lead_id, requested_discount, reason, status, ts)
            VALUES (?, ?, ?, ?, ?)
            """,
            (lead_id, requested_discount, reason, status, _utc_now()),
        )
        conn.commit()
        return int(cur.lastrowid)


def create_escalation(
    lead_id: int,
    reason: str,
    status: str = "open",
    db_path: Path | str | None = None,
) -> int:
    """Create a human escalation ticket."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO escalations (lead_id, reason, status, ts)
            VALUES (?, ?, ?, ?)
            """,
            (lead_id, reason, status, _utc_now()),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_escalations(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """List all escalations newest first."""
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM escalations ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# LLM Calls & Eval Runs
# ---------------------------------------------------------------------------

def log_llm_call(
    lead_id: int | None,
    purpose: str,
    model: str,
    latency_ms: float,
    input_tokens: int,
    output_tokens: int,
    cost_usd: float,
    success: bool,
    error: str | None = None,
    db_path: Path | str | None = None,
) -> int:
    """Log every LLM API call for observability and cost tracking."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO llm_calls (
                timestamp, lead_id, purpose, model, latency_ms,
                input_tokens, output_tokens, cost_usd, success, error
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _utc_now(),
                lead_id,
                purpose,
                model,
                round(latency_ms, 2),
                input_tokens,
                output_tokens,
                round(cost_usd, 6),
                1 if success else 0,
                error,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_llm_calls(
    limit: int = 200,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return recent LLM call logs."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM llm_calls ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def save_eval_run(
    model: str,
    total_cases: int,
    passed_cases: int,
    pass_rate: float,
    avg_score: float,
    details: list[dict[str, Any]],
    db_path: Path | str | None = None,
) -> int:
    """Persist an evaluation run summary."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO eval_runs (
                ts, model, total_cases, passed_cases, pass_rate, avg_score, details_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _utc_now(),
                model,
                total_cases,
                passed_cases,
                round(pass_rate, 4),
                round(avg_score, 4),
                json.dumps(details),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_eval_runs(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Return all recorded eval runs newest first."""
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM eval_runs ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Settings / Admin Flags
# ---------------------------------------------------------------------------

def get_setting(
    key: str,
    default: str | None = None,
    db_path: Path | str | None = None,
) -> str | None:
    """Read a key-value setting from SQLite."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return str(row["value"]) if row else default


def set_setting(
    key: str,
    value: str,
    db_path: Path | str | None = None,
) -> None:
    """Upsert a key-value setting in SQLite."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at
            """,
            (key, str(value), _utc_now()),
        )
        conn.commit()


def get_flag(key: str, default: bool = False, db_path: Path | str | None = None) -> bool:
    """Read a boolean admin flag from SQLite settings."""
    val = get_setting(key, db_path=db_path)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def set_flag(key: str, enabled: bool, db_path: Path | str | None = None) -> None:
    """Persist a boolean admin flag in SQLite settings."""
    set_setting(key, "true" if enabled else "false", db_path=db_path)


if __name__ == "__main__":
    init_db()
    added = seed_leads()
    leads = list_leads()
    print(f"Database initialized at {DB_PATH}")
    print(f"Newly seeded leads: {added} | Total leads in DB: {len(leads)}")
    no_consent = [l["name"] for l in leads if not l["consent"] and not l["opted_out"]]
    opted_out = [l["name"] for l in leads if l["opted_out"]]
    print(f"No-consent leads: {no_consent}")
    print(f"Opted-out leads: {opted_out}")
