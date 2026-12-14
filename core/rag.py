"""
ChromaDB RAG pipeline for VoltRide knowledge base.

Chunks and embeds catalog.json, faq.md, policies.md, and competitors.md into
./chroma_db (rebuilding automatically if missing or empty), and exposes
`retrieve(query, k=4)` returning matching chunks with source metadata.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import chromadb

from core import config

COLLECTION_NAME = "voltride_kb"


def _chunk_markdown(text: str, source_name: str) -> list[dict[str, str]]:
    """Split markdown into section-aware chunks."""
    chunks: list[dict[str, str]] = []
    # Split on level-2/3 headings or FAQ question markers
    if source_name == "faq.md":
        parts = re.split(r"(?=\*\*Q\d+:)", text)
    else:
        parts = re.split(r"(?=^#{2,3}\s+)", text, flags=re.MULTILINE)

    for part in parts:
        cleaned = part.strip()
        if not cleaned or len(cleaned) < 25:
            continue
        first_line = cleaned.splitlines()[0].strip("#* ").strip()
        chunks.append(
            {
                "text": cleaned,
                "source": source_name,
                "section": first_line[:80],
            }
        )
    return chunks


def _chunk_catalog(catalog_path: Path) -> list[dict[str, str]]:
    """Convert catalog.json into human-readable chunks per category/item."""
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    chunks: list[dict[str, str]] = []

    for s in data.get("scooters", []):
        w = s.get("warranty", {})
        text = (
            f"Scooter: {s['name']} (id: {s['id']}, tier: {s['tier']})\n"
            f"Ex-showroom Price: INR {s['price_inr']:,}\n"
            f"Certified Range: {s['range_km']} km | Top Speed: {s['top_speed']} km/h | "
            f"Battery: {s['battery_kwh']} kWh\n"
            f"Charging Time: {s['charging_time']}\n"
            f"Features: {', '.join(s.get('features', []))}\n"
            f"Standard Warranty: {w.get('vehicle_years')} yrs/{w.get('vehicle_km')} km vehicle, "
            f"{w.get('battery_years')} yrs/{w.get('battery_km')} km battery. "
            f"Extended Warranty: INR {w.get('extended_warranty_price_inr')} "
            f"({w.get('extended_warranty_total_years')} yrs/{w.get('extended_warranty_total_km')} km)."
        )
        chunks.append({"text": text, "source": "catalog.json", "section": s["name"]})

    acc_lines = [
        f"- {a['name']} (id: {a['id']}, {a['category']}): INR {a['price_inr']:,} — {a['description']}"
        for a in data.get("accessories", [])
    ]
    if acc_lines:
        chunks.append(
            {
                "text": "VoltRide Official Accessories:\n" + "\n".join(acc_lines),
                "source": "catalog.json",
                "section": "Accessories",
            }
        )

    emi_lines = [
        f"- {e['name']} ({e['tenure_months']} months): {e['interest_rate_pa']}% p.a., "
        f"min down payment {e['min_down_payment_pct']}%, processing fee INR {e['processing_fee_inr']}"
        for e in data.get("emi_plans", [])
    ]
    if emi_lines:
        chunks.append(
            {
                "text": "VoltRide EMI Financing Plans:\n" + "\n".join(emi_lines),
                "source": "catalog.json",
                "section": "EMI Plans",
            }
        )

    offer_lines = [
        f"- {o['name']}: INR {o['benefit_inr']:,} benefit. {o['eligibility']}"
        for o in data.get("offers", [])
    ]
    booking = data.get("booking", {})
    offer_lines.append(
        f"Test Ride: INR {booking.get('test_ride_amount_inr', 0)} ({booking.get('test_ride_duration_mins', 20)} mins). "
        f"Token Booking: INR {booking.get('token_booking_amount_inr', 2500)} "
        f"(refundable within {booking.get('token_refund_window_days', 7)} days)."
    )
    chunks.append(
        {
            "text": "VoltRide Official Offers & Booking:\n" + "\n".join(offer_lines),
            "source": "catalog.json",
            "section": "Offers & Booking",
        }
    )

    return chunks


def build_documents(data_dir: Path | None = None) -> list[dict[str, str]]:
    """Load and chunk all knowledge base files from data_dir."""
    base = data_dir or config.DATA_DIR
    docs: list[dict[str, str]] = []

    catalog_file = base / "catalog.json"
    if catalog_file.exists():
        docs.extend(_chunk_catalog(catalog_file))

    for md_name in ("faq.md", "policies.md", "competitors.md"):
        md_file = base / md_name
        if md_file.exists():
            docs.extend(_chunk_markdown(md_file.read_text(encoding="utf-8"), md_name))

    return docs


def _get_collection(chroma_dir: Path | str | None = None) -> Any:
    """Return the persistent ChromaDB collection."""
    target = Path(chroma_dir) if chroma_dir else config.CHROMA_DIR
    target.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(target))
    return client.get_or_create_collection(name=COLLECTION_NAME)


def ensure_index(
    force_rebuild: bool = False,
    chroma_dir: Path | str | None = None,
    data_dir: Path | None = None,
) -> int:
    """Build the ChromaDB index if missing/empty (or when force_rebuild=True)."""
    target = Path(chroma_dir) if chroma_dir else config.CHROMA_DIR
    target.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(target))

    if force_rebuild:
        try:
            client.delete_collection(name=COLLECTION_NAME)
        except Exception:
            pass

    collection = client.get_or_create_collection(name=COLLECTION_NAME)
    if collection.count() > 0 and not force_rebuild:
        return int(collection.count())

    docs = build_documents(data_dir=data_dir)
    if not docs:
        return 0

    collection.add(
        ids=[f"doc_{i}" for i in range(len(docs))],
        documents=[d["text"] for d in docs],
        metadatas=[{"source": d["source"], "section": d["section"]} for d in docs],
    )
    return len(docs)


def retrieve(
    query: str,
    k: int = 4,
    chroma_dir: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Retrieve top-k relevant chunks and their source names for a query."""
    if not query or not query.strip():
        return []

    ensure_index(force_rebuild=False, chroma_dir=chroma_dir)
    collection = _get_collection(chroma_dir=chroma_dir)
    count = collection.count()
    if count == 0:
        return []

    n_results = min(k, count)
    res = collection.query(query_texts=[query], n_results=n_results)

    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]

    results: list[dict[str, Any]] = []
    for text, meta, dist in zip(docs, metas, dists):
        results.append(
            {
                "text": text,
                "source": (meta or {}).get("source", "unknown"),
                "section": (meta or {}).get("section", ""),
                "distance": round(float(dist), 4),
            }
        )
    return results


if __name__ == "__main__":
    total = ensure_index(force_rebuild=True)
    print(f"Indexed {total} chunks into {config.CHROMA_DIR}")

    sample_queries = [
        "What is the real world range and charging time of VoltRide Pro?",
        "Can you give me a 10 percent discount or corporate offer?",
        "How does VoltRide compare with Ola S1 and TVS iQube?",
        "Can I charge my scooter in an apartment basement socket?",
        "What is the token booking amount and is it refundable?",
    ]
    for q in sample_queries:
        print(f"\nQuery: {q}")
        hits = retrieve(q, k=3)
        for idx, hit in enumerate(hits, 1):
            print(f"  [{idx}] source={hit['source']} | section={hit['section']} | dist={hit['distance']}")
