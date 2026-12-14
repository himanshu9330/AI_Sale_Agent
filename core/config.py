"""
Central configuration for VoltRide AI Sales Agent.
Loads secrets from environment variables (.env locally) and falls back to
Streamlit st.secrets when deployed on Streamlit Cloud.
"""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

# Project root directory
BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env file if present (local development)
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
REPORTS_DIR = BASE_DIR / "reports"
DOCS_DIR = BASE_DIR / "docs"
EVALS_DIR = BASE_DIR / "evals"


def get_secret(key: str, default: str = "") -> str:
    """Read a config value from os.environ first, then st.secrets if available."""
    val = os.getenv(key)
    if val is not None and val != "":
        return val

    try:
        import streamlit as st  # Local import so CLI/tests work without Streamlit runtime

        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass

    return default


# Storage paths
_db_rel = get_secret("VOLTRIDE_DB_PATH", "data/voltride.db")
DB_PATH = Path(_db_rel) if Path(_db_rel).is_absolute() else BASE_DIR / _db_rel

_chroma_rel = get_secret("VOLTRIDE_CHROMA_DIR", "chroma_db")
CHROMA_DIR = Path(_chroma_rel) if Path(_chroma_rel).is_absolute() else BASE_DIR / _chroma_rel

# LLM settings
OPENROUTER_API_KEY = get_secret("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = get_secret("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
GOOGLE_API_KEY = get_secret("GOOGLE_API_KEY", "")
GROQ_API_KEY = get_secret("GROQ_API_KEY", "")
LLM_PROVIDER = get_secret("LLM_PROVIDER", "auto").lower()

_use_openrouter_defaults = LLM_PROVIDER == "openrouter" or bool(OPENROUTER_API_KEY) or not (GOOGLE_API_KEY or GROQ_API_KEY)
LLM_PRIMARY_MODEL = get_secret(
    "LLM_PRIMARY_MODEL",
    "google/gemini-2.5-flash" if _use_openrouter_defaults else "gemini-2.5-flash",
)
LLM_FALLBACK_MODEL = get_secret(
    "LLM_FALLBACK_MODEL",
    "meta-llama/llama-3.3-70b-instruct" if _use_openrouter_defaults else "llama-3.3-70b-versatile",
)


def get_active_provider() -> str:
    """Return the active LLM provider ('openrouter' or 'gemini_groq')."""
    if LLM_PROVIDER in {"openrouter", "gemini_groq"}:
        return LLM_PROVIDER
    if OPENROUTER_API_KEY or not (GOOGLE_API_KEY or GROQ_API_KEY):
        return "openrouter"
    return "gemini_groq"

# Business & compliance constants
BRAND_NAME = "VoltRide"
DISCOUNT_AUTHORITY_PERCENT = 0
CONTACT_HOURS_START = 9   # 9:00 AM
CONTACT_HOURS_END = 20    # 8:00 PM
MAX_FOLLOWUP_ATTEMPTS = 3

# Approximate USD pricing per 1M tokens (input, output) for cost logging
MODEL_PRICING_USD_PER_1M: dict[str, dict[str, float]] = {
    "google/gemini-2.5-flash": {"input": 0.15, "output": 0.60},
    "gemini-2.5-flash": {"input": 0.15, "output": 0.60},
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
    "gemini-1.5-flash": {"input": 0.075, "output": 0.30},
    "meta-llama/llama-3.3-70b-instruct": {"input": 0.59, "output": 0.79},
    "llama-3.3-70b-versatile": {"input": 0.59, "output": 0.79},
    "llama-3.1-8b-instant": {"input": 0.05, "output": 0.08},
    "openai/gpt-4o-mini": {"input": 0.15, "output": 0.60},
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Compute estimated USD cost from token counts using MODEL_PRICING_USD_PER_1M."""
    rates = MODEL_PRICING_USD_PER_1M.get(model)
    if not rates:
        # Fallback match by prefix or unprefixed OpenRouter model slug
        short_name = model.split("/", 1)[-1]
        rates = MODEL_PRICING_USD_PER_1M.get(short_name)
    if not rates:
        for key, val in MODEL_PRICING_USD_PER_1M.items():
            if model.startswith(key) or model.split("/", 1)[-1].startswith(key):
                rates = val
                break
    if not rates:
        return 0.0
    in_cost = (max(0, input_tokens) / 1_000_000) * rates["input"]
    out_cost = (max(0, output_tokens) / 1_000_000) * rates["output"]
    return round(in_cost + out_cost, 6)


def is_primary_failure_simulated() -> bool:
    """Check if the Admin toggle for simulating primary LLM failure is enabled."""
    if os.getenv("SIMULATE_PRIMARY_FAILURE", "").lower() in {"1", "true", "yes"}:
        return True
    try:
        import streamlit as st

        return bool(st.session_state.get("simulate_primary_failure", False))
    except Exception:
        return False
