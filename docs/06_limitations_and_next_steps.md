# 06. Limitations & Next Steps

## Current Limitations (Honest Assessment)
1. **Simulated Messaging Channels**: WhatsApp, SMS, and Email are persisted in SQLite (`messages`, `followups`) rather than dispatched via live Twilio/WhatsApp Business/SendGrid webhooks.
2. **Text-Only (No Voice)**: No telephony/IVR or voice-note transcription; voice-heavy Indian two-wheeler buyers would benefit from Whisper/Gemini Live audio support.
3. **Small Static Knowledge Base**: 4 curated files (50 ChromaDB chunks) for 3 scooter models. Real dealerships require live inventory, city-specific RTO/on-road tax tables, and live Experience Center slot calendars.
4. **LLM-Weighted Lead Scoring**: Lead score (0–100) is produced by `analysis.py` per turn rather than a calibrated ML propensity model trained on historical conversions.
5. **Single-Node SQLite + Local ChromaDB**: Ideal for a single-instance Streamlit Cloud demo, but ephemeral container restarts reseed SQLite from `leads_seed.csv` unless backed by managed Postgres/Supabase.

## Privacy & Compliance Posture
- All 20 seed leads use synthetic names, fake `+91-90000xxxxx` numbers, and illustrative prices.
- Consent (`consent=false`) and opt-out (`opted_out=true`) are enforced deterministically in code before any proactive outreach.

## What I Would Build Next
1. **Managed Persistence**: Swap SQLite for Supabase/Postgres and managed vector storage so conversation state survives container redeploys.
2. **Live WhatsApp Cloud API + Webhook**: Connect `agent.respond()` and `followup.plan_followups()` to real WhatsApp templates with 24h session-window compliance.
3. **Live Test-Ride Calendar & Payment Link**: Integrate dealership slot availability and Razorpay/UPI links for the ₹2,500 refundable token booking.
4. **Multilingual Voice Support**: Add Hindi, Marathi, Tamil, and Kannada voice-note support for Tier-2/Tier-3 buyers.
