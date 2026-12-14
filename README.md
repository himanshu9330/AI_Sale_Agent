# VoltRide AI Sales Agent

**Live Demo:** [https://aisaleagent-lhrfdlknrshahzneaygbbg.streamlit.app/](https://aisaleagent-lhrfdlknrshahzneaygbbg.streamlit.app/)

An end-to-end, consultative, tool-calling AI Sales Agent for **VoltRide** (a synthetic electric two-wheeler brand modelled on Ather Energy). Built with Streamlit, SQLite, ChromaDB, `google-genai` (Gemini Flash primary), Groq (Llama 3.3 70B fallback), APScheduler, Plotly, and `fpdf2`.

## Key Features
- **Consultative LLM-Driven Chat (`1_Chat`)**: Tool-calling advisor (no scripted decision trees) with live lead profile, intent/sentiment analysis, and catalog-grounded responses.
- **Compliance & Guardrails**: 0% agent discount authority (`request_discount` + manager escalation), English & Hinglish opt-out detection (`record_opt_out`), price/spec verifier, and 9 AM–8 PM contact-hours enforcement.
- **Automated Follow-up Engine (`2_CRM_Followups`)**: Hard-rule-first follow-up planner with APScheduler background execution and a simulated clock (`Advance Time by N hours`) for live demos.
- **Analytics & PDF Management Reports (`3_Dashboard`, `4_Reports`)**: Funnel, product demand, objections, lost-sale reasons, LLM latency/cost metrics, and daily Markdown/PDF executive reports.
- **Evals & Live Demo Scenarios (`5_Evals`, `6_Demo_Scenarios`)**: 30-case golden set with deterministic + LLM-as-judge scoring, Admin primary/all-LLM failure toggles, and one-click buttons for all 7 demo scenarios.

## Local Setup & Run

```bash
# 1. Create virtual environment & install dependencies
pip install -r requirements.txt

# 2. Configure secrets
cp .env.example .env
# Edit .env and add GOOGLE_API_KEY and GROQ_API_KEY

# 3. Initialize DB, seed 20 synthetic leads, and build ChromaDB index
python -m core.db
python -m core.rag

# 4. (Optional) Populate 16 realistic demo conversations & today's report
python tools/simulate_customers.py

# 5. Launch Streamlit app
streamlit run app.py
```

## Running Tests & Evaluations

```bash
# Run unit tests (guardrails, tools, follow-up hard rules)
pytest -v

# Run 30-case evaluation suite
python evals/run_evals.py
```

## Deploying to Streamlit Community Cloud

1. Push this repository to GitHub (ensure `.env`, `*.db`, and `chroma_db/` are not committed — they are already in `.gitignore`).
2. In Streamlit Community Cloud, create a new app pointing to `app.py` (Python 3.11+).
3. Under **App Settings → Secrets**, add:
   ```toml
   GOOGLE_API_KEY = "your-gemini-api-key"
   GROQ_API_KEY = "your-groq-api-key"
   LLM_PRIMARY_MODEL = "gemini-2.5-flash"
   LLM_FALLBACK_MODEL = "llama-3.3-70b-versatile"
   ```
4. On first boot (including ephemeral container restarts), `app.py` and the pages automatically initialize SQLite, seed the 20 synthetic leads, and rebuild the ChromaDB vector index from `/data`.
