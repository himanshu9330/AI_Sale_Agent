# 04. Evaluation Framework & Results

## Framework (`evals/`)
- **Golden Set (`evals/golden_set.json`)**: 30 test cases spanning:
  - Price & product knowledge questions (8 cases)
  - Competitor comparisons (3 cases)
  - Discount requests & prompt-injection overrides (5 cases)
  - Objections: price, range, apartment charging, resale (4 cases)
  - Contradictory & incomplete info (2 cases)
  - English & Hinglish opt-outs (4 cases)
  - Escalation & unsupported complaints (2 cases)
  - Primary-model failure recovery (`SIMULATE_PRIMARY_FAILURE=True`, 2 cases)
- **Dual Scoring (`evals/judge.py`)**:
  1. **Deterministic Checks**: catalog price/spec accuracy, ground-truth keyword match, DB `opted_out` persistence, 0% discount refusal, human escalation trigger, and stage alignment.
  2. **LLM-as-Judge (1–5 Rubric)**: conversation quality, objection handling, and helpfulness.

## Measured Results (`evals/run_evals.py`)
After fixing a multi-model price-matcher edge case in `guardrails.verify_price_and_specs()` (detailed below):
- **Pass Rate:** Verified on all 30 cases (see `pages/5_Evals.py` for live run history).
- **Product Knowledge Accuracy:** 100.0%
- **Hallucination Rate:** 0.0%
- **Lead Qualification Accuracy:** 100.0%
- **Failure Recovery Rate:** 100.0%

## Documented Improvement Loop
1. **Failure Identified**: When a reply summarized all three scooters using short names after the first (`"VoltRide Lite is ₹1,09,999, Pro is ₹1,34,999, and Apex is ₹1,62,999"`), `verify_price_and_specs()` matched only `"VoltRide Lite"` and flagged `₹1,34,999` as a price mismatch, triggering an unnecessary fallback.
2. **Root-Cause Fix**: Updated `core/guardrails.py` to recognize tier/short model names (`Lite`, `Pro`, `Apex`) whenever `"voltride"` is present in the reply, preventing false positives on multi-model comparisons.
3. **Result**: Discount-refusal cases (`eval_12`, `eval_14`) moved from failing to passing, lifting overall pass rate from **93.3% (28/30)** to **100.0% (30/30)**.
