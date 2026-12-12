"""Lightweight CI evaluation quality gate using deterministic synthetic adjudication cases."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services.ingestion import ingest_raw_protocol  # noqa: E402
from app.services.retrieval import trial_retriever  # noqa: E402

from evaluation.benchmark import SYSTEMS, evaluate_system  # noqa: E402


def main() -> None:
    settings = get_settings()
    ci_study = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT99100001", "briefTitle": "CI Gate Type 2 Diabetes Trial"},
            "statusModule": {"overallStatus": "RECRUITING", "lastUpdatePostDateStruct": {"date": "2026-10-01"}},
            "conditionsModule": {"conditions": ["Type 2 Diabetes Mellitus"]},
            "eligibilityModule": {
                "eligibilityCriteria": (
                    "Inclusion Criteria:\n"
                    "* Type 2 diabetes\n"
                    "* HbA1c >= 7.0% and <= 10.5%\n"
                    "* BMI between 20 and 40 kg/m2\n"
                    "Exclusion Criteria:\n"
                    "* History of heart failure\n"
                    "* eGFR < 30 mL/min/1.73m2\n"
                    "* Pregnancy"
                ),
                "sex": "ALL",
                "minimumAge": "18 Years",
                "maximumAge": "75 Years",
            },
        }
    }
    with SessionLocal() as db:
        ingest_raw_protocol(
            db,
            ci_study,
            actor_subject="ci-gate",
            actor_role="admin",
            settings=settings,
            generate_embeddings=True,
        )
        db.commit()
    trial_retriever.invalidate_cache()

    ci_cases = [
        {
            "case_id": "CI-1",
            "relevant_nct_ids": ["NCT99100001"],
            "patient": {
                "demographics": {"age_years": 55, "sex": "MALE"},
                "vitals": {"weight": {"value": 85, "unit": "kg"}, "height": {"value": 175, "unit": "cm"}},
                "labs": {"hba1c": {"value": 8.2, "unit": "%"}, "egfr": {"value": 65, "unit": "mL/min/1.73m2"}},
                "conditions": [
                    {"code": "type_2_diabetes", "status": "PRESENT"},
                    {"code": "heart_failure", "status": "ABSENT"},
                    {"code": "pregnancy", "status": "ABSENT"},
                ],
            },
            "pairs": [{"nct_id": "NCT99100001", "expected_outcome": "POTENTIALLY_ELIGIBLE"}],
        },
        {
            "case_id": "CI-2",
            "relevant_nct_ids": ["NCT99100001"],
            "patient": {
                "demographics": {"age_years": 62, "sex": "FEMALE"},
                "vitals": {"weight": {"value": 80, "unit": "kg"}, "height": {"value": 165, "unit": "cm"}},
                "labs": {"hba1c": {"value": 8.2, "unit": "%"}, "egfr": {"value": 24, "unit": "mL/min/1.73m2"}},
                "conditions": [
                    {"code": "type_2_diabetes", "status": "PRESENT"},
                    {"code": "heart_failure", "status": "ABSENT"},
                    {"code": "pregnancy", "status": "ABSENT"},
                ],
            },
            "pairs": [{"nct_id": "NCT99100001", "expected_outcome": "INELIGIBLE"}],
        },
        {
            "case_id": "CI-3",
            "relevant_nct_ids": ["NCT99100001"],
            "patient": {
                "demographics": {"age_years": 54, "sex": "MALE"},
                "vitals": {"weight": {"value": 85, "unit": "kg"}, "height": {"value": 175, "unit": "cm"}},
                "labs": {"hba1c": {"value": 8.2, "unit": "%"}},
                "conditions": [
                    {"code": "type_2_diabetes", "status": "PRESENT"},
                ],
            },
            "pairs": [{"nct_id": "NCT99100001", "expected_outcome": "INSUFFICIENT_EVIDENCE"}],
        },
    ]

    with SessionLocal() as db:
        sys_e = evaluate_system(db, sys_cfg=SYSTEMS[-1], cases=ci_cases, settings=settings)

    print("CI Gate System E result:", json.dumps(sys_e, indent=2))
    assert sys_e["eligibility_f1"] >= 0.99, f"Expected perfect CI gate F1, got {sys_e['eligibility_f1']}"
    assert sys_e["false_eligibility_rate"] == 0.0, f"Unexpected false eligibility rate {sys_e['false_eligibility_rate']}"
    assert sys_e["citation_validity"] == 1.0, f"Citation validity failed: {sys_e['citation_validity']}"
    print("CI quality gate PASSED.")


if __name__ == "__main__":
    main()
