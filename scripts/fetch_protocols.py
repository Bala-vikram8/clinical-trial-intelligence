"""Fetch >= 120 real clinical trial protocols from ClinicalTrials.gov API v2.

Preserves raw protocol JSON payloads, NCT IDs, retrieval timestamps, update dates,
and eligibility sections without modification for reproducible Pipeline A ingestion.
"""
from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.clinicaltrials_client import ClinicalTrialsClient, extract_protocol_metadata  # noqa: E402

DOMAIN_QUERIES: list[tuple[str, int]] = [
    ("Type 2 Diabetes Mellitus", 25),
    ("Heart Failure", 22),
    ("Non-Small Cell Lung Cancer", 22),
    ("Breast Cancer", 18),
    ("Chronic Obstructive Pulmonary Disease", 16),
    ("Asthma", 14),
    ("Rheumatoid Arthritis", 14),
    ("Chronic Kidney Disease", 16),
]


def main() -> None:
    client = ClinicalTrialsClient(timeout_seconds=25.0)
    seen_ncts: dict[str, dict] = {}

    for cond, target_n in DOMAIN_QUERIES:
        print(f"Fetching up to {target_n} protocols for condition='{cond}'...")
        studies = client.search_studies(
            query_cond=cond,
            status_filter=["RECRUITING", "ACTIVE_NOT_RECRUITING", "COMPLETED"],
            page_size=25,
            max_studies=target_n,
        )
        added = 0
        for st in studies:
            ident = (st.get("protocolSection") or {}).get("identificationModule") or {}
            elig = (st.get("protocolSection") or {}).get("eligibilityModule") or {}
            nct = str(ident.get("nctId", "")).upper().strip()
            crit_text = str(elig.get("eligibilityCriteria", "")).strip()
            if not nct or not crit_text:
                continue
            if nct not in seen_ncts:
                seen_ncts[nct] = st
                added += 1
        print(f"  -> {added} unique protocols with eligibility criteria added (total={len(seen_ncts)})")

    raw_dir = ROOT / "data" / "raw"
    proc_dir = ROOT / "data" / "processed"
    raw_dir.mkdir(parents=True, exist_ok=True)
    proc_dir.mkdir(parents=True, exist_ok=True)

    retrieved_at = datetime.now(UTC).isoformat()
    studies_list = list(seen_ncts.values())

    raw_out = raw_dir / "protocols_raw.json"
    raw_out.write_text(
        json.dumps(
            {
                "source": "ClinicalTrials.gov API v2",
                "retrieved_at": retrieved_at,
                "protocol_count": len(studies_list),
                "studies": studies_list,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    manifest_items = []
    for st in studies_list:
        meta = extract_protocol_metadata(st)
        manifest_items.append(
            {
                "nct_id": meta["nct_id"],
                "title": meta["title"],
                "status": meta["status"],
                "phase": meta["phase"],
                "conditions": meta["conditions"],
                "last_update_post_date": meta["last_update_post_date"],
                "sex": meta["sex"],
                "minimum_age_years": meta["minimum_age_years"],
                "maximum_age_years": meta["maximum_age_years"],
                "content_hash": meta["content_hash"],
            }
        )

    manifest_out = proc_dir / "protocols_manifest.json"
    manifest_out.write_text(
        json.dumps(
            {
                "retrieved_at": retrieved_at,
                "protocol_count": len(manifest_items),
                "protocols": manifest_items,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Saved {len(studies_list)} raw protocols to {raw_out}")


if __name__ == "__main__":
    main()
