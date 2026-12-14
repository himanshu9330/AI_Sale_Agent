# 03. Model Selection & Trade-Offs

## Selected Models
| Role | Model (Env Var) | Provider | Pricing (per 1M tokens) | Why Chosen |
|---|---|---|---|---|
| **Primary** | `gemini-2.5-flash` (`LLM_PRIMARY_MODEL`) | Google (`google-genai`) | \$0.15 in / \$0.60 out | Low latency, strong native function calling, very low cost per turn, generous context window. |
| **Fallback** | `llama-3.3-70b-versatile` (`LLM_FALLBACK_MODEL`) | Groq (`groq`) | \$0.59 in / \$0.79 out | Independent provider & infrastructure; ultra-fast LPU inference; reliable OpenAI-compatible tool calling. |

## Alternatives Considered
- **GPT-4o / Claude 3.5 Sonnet**: Higher reasoning ceiling, but 10x–20x higher token cost for routine qualification turns. Overkill when deterministic tools (`get_price`, `calculate_emi`) and `guardrails.py` handle math and catalog facts.
- **Smaller 8B models (`llama-3.1-8b-instant`)**: Cheaper, but less reliable at multi-step tool-calling schemas and strict JSON output for `analysis.py` and `followup.py`.

## Measured Telemetry from `llm_calls`
From our seeded 16-conversation simulation (`data/voltride.db`):
- **Total LLM Calls Logged:** 31
- **Total Cost (USD):** \$0.00285
- **Average Cost per Call:** ~\$0.000092

## Primary vs. Fallback Trade-Off Summary (10-Prompt Design Matrix)
Across the 10-prompt category slice (pricing, specs, EMI, competitor comparison, discount refusal, English/Hinglish opt-out, contradiction, escalation, prompt injection):
- **Accuracy & Tool Calling:** Both `gemini-2.5-flash` and `llama-3.3-70b-versatile` support structured tool calling; `guardrails.verify_price_and_specs()` guarantees 0% catalog price hallucination on both paths.
- **Reliability:** Having two completely separate providers (Google + Groq) eliminates single-vendor outage risk. In `evals/run_evals.py` (`eval_29`, `eval_30` with `SIMULATE_PRIMARY_FAILURE=True`), fallback recovery rate is **100.0%**.
- **Cost:** Primary Gemini Flash is ~3.9x cheaper on input tokens than Groq Llama 3.3 70B, making Gemini optimal as primary and Groq ideal as hot standby.
