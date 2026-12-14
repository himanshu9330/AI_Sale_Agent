# 05. Unit Economics & Break-Even Analysis

## Measured AI Costs (`data/voltride.db`)
From the populated 20-lead / 16-conversation database:
- **Total LLM Calls:** 31
- **Total AI Spend:** \$0.00285 (~₹0.24 at ₹85/USD)
- **Cost per Conversation:** \$0.000178 (~₹0.015)
- **Cost per Qualified Lead (10 qualified):** \$0.000285 (~₹0.024)
- **Cost per Test Ride Booked (5 booked):** \$0.00057 (~₹0.048)
- **Cost per Final Token Conversion (1 converted):** \$0.00285 (~₹0.24)

## Comparison vs. Human Inside-Sales Agent (Illustrative)
| Metric | Human Inside-Sales Rep (Assumed) | VoltRide AI Sales Agent (Measured) |
|---|---|---|
| **Monthly Cost** | ₹25,000 / month (~₹833/day) | < ₹50 / month at 1,000 leads/month |
| **Conversations / Day** | ~30–40 leads/day (9 AM–8 PM) | Unlimited concurrent, 24/7 response |
| **Cost per Qualified Lead** | ~₹25–₹40 (labour + telephony) | **~₹0.024** (AI inference only) |
| **Policy Compliance** | Variable (manual auditing) | 100% deterministic opt-out & 0% discount guardrails |

## Break-Even & ROI
- Even at **10x** higher token usage (e.g., 8-turn conversations with full RAG + analysis + follow-ups), AI cost per qualified lead remains under **₹0.25** (\$0.003).
- A single incremental scooter sale (₹1,09,999–₹1,62,999 ex-showroom) or even a single saved inside-sales hour covers months of LLM API spend.
- The primary operational cost is **human manager time on escalated leads**, which is why `escalate_to_human` is reserved strictly for custom discounts, angry customers, and safety/legal issues.
