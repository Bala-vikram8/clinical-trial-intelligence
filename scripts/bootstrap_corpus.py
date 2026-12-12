"""Bootstrap PostgreSQL + pgvector corpus from fetched ClinicalTrials.gov raw JSON
and generated synthetic patient JSONL splits.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.db.models import Protocol, SyntheticPatient  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services.ingestion import ingest_raw_protocol  # noqa: E402
from app.services.retrieval import trial_retriever  # noqa: E402


def load_protocols() -> int:
    raw_path = ROOT / "data" / "raw" / "protocols_raw.json"
    if not raw_path.exists():
        raise FileNotFoundError(f"Missing {raw_path}; run scripts/fetch_protocols.py first.")
    payload = json.loads(raw_path.read_text(encoding="utf-8"))
    studies = payload.get("studies", [])
    settings = get_settings()

    print(f"Ingesting {len(studies)} protocols with provider='{settings.embedding_provider}'...", flush=True)
    t0 = time.perf_counter()
    ingested_new = 0
    with SessionLocal() as db:
        for idx, study in enumerate(studies, start=1):
            _, _, created_new = ingest_raw_protocol(
                db,
                study,
                actor_subject="system-bootstrap",
                actor_role="admin",
                settings=settings,
                generate_embeddings=True,
            )
            db.commit()
            if created_new:
                ingested_new += 1
            if idx % 10 == 0 or idx == len(studies):
                print(
                    f"  Committed {idx}/{len(studies)} protocols (new_versions={ingested_new}, elapsed={time.perf_counter()-t0:.1f}s)",
                    flush=True,
                )
    trial_retriever.invalidate_cache()
    with SessionLocal() as db:
        total = len(db.execute(select(Protocol.id)).all())
    print(f"Protocol corpus ready: total_protocols={total}")
    return total


def load_patients() -> int:
    pt_dir = ROOT / "data" / "synthetic_patients"
    files = [pt_dir / "patients_dev.jsonl", pt_dir / "patients_test.jsonl"]
    inserted = 0
    with SessionLocal() as db:
        existing_codes = set(db.execute(select(SyntheticPatient.patient_code)).scalars().all())
        for fp in files:
            if not fp.exists():
                continue
            with fp.open("r", encoding="utf-8") as f:
                for line in f:
                    rec = json.loads(line)
                    if rec["patient_code"] in existing_codes:
                        continue
                    db.add(
                        SyntheticPatient(
                            patient_code=rec["patient_code"],
                            cohort=rec["cohort"],
                            age_years=rec["age_years"],
                            sex=rec["sex"],
                            raw_profile=rec["raw_profile"],
                            normalized_profile=rec["normalized_profile"],
                        )
                    )
                    existing_codes.add(rec["patient_code"])
                    inserted += 1
                    if inserted % 200 == 0:
                        db.commit()
        db.commit()
        total = len(db.execute(select(SyntheticPatient.id)).all())
    print(f"Synthetic patient corpus ready: inserted={inserted}, total_patients={total}")
    return total


if __name__ == "__main__":
    load_protocols()
    load_patients()
