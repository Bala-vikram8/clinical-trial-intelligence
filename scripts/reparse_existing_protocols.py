"""Re-parse raw eligibility criteria across active protocol versions without resetting embeddings."""
from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import delete, select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.db.models import EligibilityCriterion, Protocol, ProtocolChunk, ProtocolVersion  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services.clinicaltrials_client import extract_protocol_metadata  # noqa: E402
from app.services.criterion_parser import structure_aware_chunk_protocol  # noqa: E402


def main() -> None:
    _ = get_settings()
    updated = 0
    with SessionLocal() as db:
        rows = db.execute(
            select(ProtocolVersion, Protocol)
            .join(Protocol, ProtocolVersion.protocol_id == Protocol.id)
        ).all()
        for pv, proto in rows:
            meta = extract_protocol_metadata(pv.raw_payload)
            pv.raw_eligibility_text = meta["raw_eligibility_text"]
            chunk_specs, crit_specs = structure_aware_chunk_protocol(
                nct_id=proto.nct_id,
                title=meta["title"],
                brief_summary=meta["brief_summary"],
                conditions=meta["conditions"],
                interventions=meta["interventions"],
                raw_eligibility_text=meta["raw_eligibility_text"],
                sex=meta["sex"],
                minimum_age_years=meta["minimum_age_years"],
                maximum_age_years=meta["maximum_age_years"],
            )
            existing_chunks = db.execute(
                select(ProtocolChunk).where(ProtocolChunk.protocol_version_id == pv.id)
            ).scalars().all()
            chunk_by_idx = {c.chunk_index: c for c in existing_chunks}
            sum_chunk_id = next(
                (c.id for c in existing_chunks if c.section_type == "SUMMARY"),
                existing_chunks[0].id if existing_chunks else None,
            )

            span_to_chunk_id = {}
            for spec in chunk_specs:
                existing = chunk_by_idx.get(spec.chunk_index)
                if existing is not None:
                    existing.section_type = spec.section_type
                    existing.text = spec.text
                    existing.char_start = spec.char_start
                    existing.char_end = spec.char_end
                    if spec.section_type == "CRITERION":
                        span_to_chunk_id[(spec.char_start, spec.char_end)] = existing.id
                else:
                    new_chunk = ProtocolChunk(
                        protocol_version_id=pv.id,
                        nct_id=proto.nct_id,
                        chunk_index=spec.chunk_index,
                        section_type=spec.section_type,
                        text=spec.text,
                        char_start=spec.char_start,
                        char_end=spec.char_end,
                        embedding=None,
                    )
                    db.add(new_chunk)
                    db.flush()
                    if spec.section_type == "CRITERION":
                        span_to_chunk_id[(spec.char_start, spec.char_end)] = new_chunk.id

            db.execute(delete(EligibilityCriterion).where(EligibilityCriterion.protocol_version_id == pv.id))
            for cspec in crit_specs:
                linked_cid = span_to_chunk_id.get((cspec.char_start, cspec.char_end), sum_chunk_id)
                db.add(
                    EligibilityCriterion(
                        protocol_version_id=pv.id,
                        chunk_id=linked_cid,
                        criterion_index=cspec.criterion_index,
                        polarity=cspec.polarity,
                        raw_text=cspec.raw_text,
                        normalized_text=cspec.normalized_text,
                        char_start=cspec.char_start,
                        char_end=cspec.char_end,
                        is_supported=cspec.is_supported,
                        unsupported_reason=cspec.unsupported_reason,
                        rule_ast=cspec.rule_ast,
                        parse_confidence=cspec.parse_confidence,
                    )
                )
            updated += 1
        db.commit()
    print(f"Reparsed {updated} active protocol versions cleanly.", flush=True)


if __name__ == "__main__":
    main()
