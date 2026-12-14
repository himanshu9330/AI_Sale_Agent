# 02. System Architecture

## High-Level Architecture

```mermaid
flowchart TD
    UI["Streamlit Multipage UI (app.py + /pages)"] --> Agent["core/agent.py (Tool-Calling Loop)"]
    UI --> CRM["pages/2_CRM_Followups.py"]
    UI --> Dash["pages/3_Dashboard.py & 4_Reports.py"]
    UI --> EvalUI["pages/5_Evals.py & 6_Demo_Scenarios.py"]

    Agent --> Guard["core/guardrails.py (Opt-out + Price/Spec Verifier)"]
    Agent --> LLM["core/llm.py (Gemini Primary -> Groq Fallback)"]
    Agent --> Tools["core/tools.py (Catalog, EMI, Booking, Escalation)"]
    Agent --> Analysis["core/analysis.py (Intent, Sentiment, Stage, Score)"]

    Tools --> RAG["core/rag.py (ChromaDB ./chroma_db)"]
    Tools --> DB["core/db.py (SQLite data/voltride.db)"]
    LLM --> DB
    Analysis --> DB

    Sched["APScheduler (3m Follow-ups + 20:05 Daily Report)"] --> Followup["core/followup.py"]
    Sched --> Report["core/reporting.py"]
    Followup --> Guard
    Followup --> LLM
    Followup --> DB
    Report --> DB
    Report --> LLM
```

## Component Responsibilities
- **`core/config.py`**: Loads `.env` locally and `st.secrets` on Streamlit Cloud; holds pricing rates and compliance constants (`CONTACT_HOURS_START=9`, `CONTACT_HOURS_END=20`, `MAX_FOLLOWUP_ATTEMPTS=3`, `DISCOUNT_AUTHORITY_PERCENT=0`).
- **`core/db.py`**: SQLite persistence for 10 tables (`leads`, `messages`, `interactions`, `followups`, `appointments`, `discount_requests`, `escalations`, `llm_calls`, `eval_runs`, `settings`).
- **`core/llm.py`**: Single `chat()` gateway with 1 retry + backoff on primary (`google-genai`), automatic fallback to Groq (`llama-3.3-70b-versatile`), graceful outage escalation, and full `llm_calls` telemetry.
- **`core/rag.py`**: Chunks and embeds `catalog.json`, `faq.md`, `policies.md`, and `competitors.md` into ChromaDB (50 chunks), rebuilding automatically on ephemeral storage if missing.
- **`core/tools.py`**: 11 tool functions with OpenAI-style JSON schemas; enforces read-only catalog pricing and DB-persisted state mutations.
- **`core/guardrails.py`**: Deterministic + LLM opt-out detection (English & Hinglish), post-draft price/spec/discount verification with 1-shot regeneration, and contact-hours/consent checks.
- **`core/followup.py`**: Hard-rule-first follow-up planner + simulated clock + APScheduler background runner.
- **`core/reporting.py`**: SQL metrics, 8-section LLM management insights, Markdown + `fpdf2` PDF export, and SMTP / simulated email delivery.

## Follow-up & Consent Data Flow
1. Every inbound message passes through `guardrails.detect_opt_out()` first.
2. Any opt-out phrase sets `opted_out = 1`, `consent = 0`, `status = 'opted_out'`, and cancels all `pending` follow-ups in SQLite.
3. `followup.plan_followups()` evaluates hard rules (consent, opt-out, terminal status, 9 AM–8 PM window, 24h cooldown, max 3 attempts) **before** calling any LLM.
