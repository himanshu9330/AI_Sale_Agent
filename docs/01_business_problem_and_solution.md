# 01. Business Problem & Solution

## Business Context
**VoltRide** is a synthetic electric two-wheeler (E2W) brand modelled on Ather Energy, selling three scooter tiers:
- **VoltRide Lite (Entry):** ₹1,09,999 — 105 km certified range, 75 km/h
- **VoltRide Pro (Mid):** ₹1,34,999 — 135 km certified range, 90 km/h
- **VoltRide Apex (Premium):** ₹1,62,999 — 160 km certified range, 100 km/h

Alongside scooters, VoltRide offers 5 accessories, 3 EMI financing plans (12/24/36 months), extended battery warranty up to 8 years / 80,000 km, and two official offers (₹5,000 Exchange Bonus, ₹10,000 illustrative State EV Subsidy).

## Customer Segments & Sales Journey
1. **Daily Urban Commuters** (budget ₹1.1L–₹1.4L): focused on real-world range, EMI, and running cost.
2. **Enthusiast / Tech Buyers** (₹1.6L+): focused on top speed, ABS, fast charging, and connected TFT features.
3. **First-Time EV Switchers**: concerned about monsoon waterproofing (IP67), apartment/RWA charging, and battery resale value.

**Sales Funnel & Conversion Definition:**
- `new` → `engaged` → `qualified` → `test_ride_booked` (**Qualified Conversion**) → `negotiation` → `converted` (**Final Conversion**: ₹2,500 refundable token booking).

## Pain Points & Top Objections
- **Slow lead response & inconsistent specs:** Human reps miss off-hours inquiries or quote inconsistent offers.
- **Top customer objections:** upfront price vs. petrol scooters, real-world range anxiety, apartment basement charging / RWA NOCs, battery degradation/resale, and competitor comparisons (Ola S1, TVS iQube, Bajaj Chetak).

## Where AI Creates Measurable Value
- **Instant, 24/7 consultative qualification** across budget, commute, charging access, and timeline.
- **Zero-hallucination catalog grounding** via tool calling (`get_price`, `calculate_emi`) and post-generation verification.
- **Strict policy & compliance enforcement** (0% ad-hoc discount authority, instant English/Hinglish opt-out blocking, 9 AM–8 PM follow-up hours).
- **Automated management intelligence** turning raw conversations into funnel metrics, objection trends, and prioritized daily actions.
