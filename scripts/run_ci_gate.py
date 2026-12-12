"""CI evaluation quality gate verifying separated Retrieval, Isolated Eligibility (F),
and Complete Pipeline (G) invariants including missed-trial penalty, empty-criteria fail-safe,
and exact citation offset verification.
"""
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

from evaluation.benchmark import SystemConfig, evaluate_system  # noqa: E402


def main() -> None:
    settings = get_settings()
    ci_studies = [
        {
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
        },
        {
            "protocolSection": {
                "identificationModule": {"nctId": "NCT99100002", "briefTitle": "CI Gate Empty Criteria Safety Trial"},
                "statusModule": {"overallStatus": "RECRUITING", "lastUpdatePostDateStruct": {"date": "2026-10-01"}},
                "conditionsModule": {"conditions": ["Type 2 Diabetes Mellitus"]},
                "eligibilityModule": {
                    "eligibilityCriteria": "",
                    "sex": "ALL",
                    "minimumAge": "18 Years",
                    "maximumAge": "75 Years",
                },
            }
        },
        {
            "protocolSection": {
                "identificationModule": {"nctId": "NCT99100003", "briefTitle": "CI Gate NSCLC Oncology Distractor Trial"},
                "statusModule": {"overallStatus": "RECRUITING", "lastUpdatePostDateStruct": {"date": "2026-10-01"}},
                "conditionsModule": {"conditions": ["Non-Small Cell Lung Cancer"]},
                "eligibilityModule": {
                    "eligibilityCriteria": (
                        "Inclusion Criteria:\n"
                        "* Non-small cell lung cancer\n"
                        "* ECOG performance status 0 or 1\n"
                        "Exclusion Criteria:\n"
                        "* Active brain metastases"
                    ),
                    "sex": "ALL",
                    "minimumAge": "18 Years",
                    "maximumAge": "80 Years",
                },
            }
        },
    ]
    with SessionLocal() as db:
        for study in ci_studies:
            ingest_raw_protocol(
                db,
                study,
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
            "domain": "diabetes",
            "relevant_nct_ids": ["NCT99100001"],
            "patient": {
                "demographics": {"age_years": 55, "sex": "MALE"},
                "vitals": {"weight": {"value": 85, "unit": "kg"}, "height": {"value": 175, "unit": "cm"}},
                "labs": {"hba1c": {"value": 8.2, "unit": "%"}, "egfr": {"value": 65, "unit": "mL/min/1.73m2"}},
                "conditions": [
                    {"code": "type_2_diabetes", "status": "PRESENT"},
                    {"code": "heart_failure", "status": "ABSENT"},
                    {"code": "pregnancy", "status": "ABSENT"},
                    {"code": "nsclc", "status": "ABSENT"},
                ],
            },
            "pairs": [
                {"nct_id": "NCT99100001", "expected_outcome": "POTENTIALLY_ELIGIBLE", "is_relevant_trial": True},
                {"nct_id": "NCT99100002", "expected_outcome": "INSUFFICIENT_EVIDENCE", "is_relevant_trial": True},
                {"nct_id": "NCT99100003", "expected_outcome": "INELIGIBLE", "is_relevant_trial": False},
            ],
        },
        {
            "case_id": "CI-2",
            "domain": "diabetes",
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
            "pairs": [{"nct_id": "NCT99100001", "expected_outcome": "INELIGIBLE", "is_relevant_trial": True}],
        },
        {
            "case_id": "CI-3",
            "domain": "diabetes",
            "relevant_nct_ids": ["NCT99100001"],
            "patient": {
                "demographics": {"age_years": 54, "sex": "MALE"},
                "vitals": {"weight": {"value": 85, "unit": "kg"}, "height": {"value": 175, "unit": "cm"}},
                "labs": {"hba1c": {"value": 8.2, "unit": "%"}},
                "conditions": [
                    {"code": "type_2_diabetes", "status": "PRESENT"},
                ],
            },
            "pairs": [{"nct_id": "NCT99100001", "expected_outcome": "INSUFFICIENT_EVIDENCE", "is_relevant_trial": True}],
        },
    ]

    cfg_f = SystemConfig("F", "F. Isolated Deterministic Eligibility (CI Gate)", "eligibility", "none", 10)
    cfg_g = SystemConfig("G", "G. Complete Pipeline (CI Gate)", "complete_pipeline", "hybrid_adaptive", 10)

    with SessionLocal() as db:
        res_f = evaluate_system(db, sys_cfg=cfg_f, cases=ci_cases, settings=settings)
        res_g = evaluate_system(db, sys_cfg=cfg_g, cases=ci_cases, settings=settings)

    print("CI Gate Config F (Isolated Eligibility):", json.dumps(res_f, indent=2))
    print("CI Gate Config G (Complete Pipeline):", json.dumps(res_g, indent=2))

    assert res_f["eligibility_f1"] >= 0.99, f"Expected isolated F1 >= 0.99, got {res_f['eligibility_f1']}"
    assert res_f["false_eligibility_rate"] == 0.0, f"Unexpected false eligibility rate {res_f['false_eligibility_rate']}"
    assert res_f["citation_validity"] >= 0.99, f"Citation validity failed: {res_f['citation_validity']}"

    assert res_g["false_eligibility_rate"] == 0.0, f"Complete pipeline false eligibility: {res_g['false_eligibility_rate']}"
    assert res_g["citation_validity"] >= 0.99, f"Complete pipeline citation validity: {res_g['citation_validity']}"
    print("CI quality gate PASSED (Isolated Eligibility + Complete Pipeline).")


if __name__ == "__main__":
    main()
