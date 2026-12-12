"""Independently authored expanded clinical adjudication dataset builder (v2, >= 300 pairs).

PROVENANCE & INDEPENDENCE NOTICE:
- Every patient-trial ground-truth label in this file is derived strictly from manual reading
  of the raw ClinicalTrials.gov API v2 eligibility text stored in `data/raw/protocols_raw.json`
  and explicit clinical rubric rules encoded directly here.
- This script NEVER imports or invokes `app.services.eligibility_engine`, `criterion_parser`,
  or `retrieval`.
- Provenance classification: Independently authored from public ClinicalTrials.gov protocol
  criteria with AI-assisted engineering verification; NOT reviewed or signed off by a licensed
  physician or clinical investigator.

Output: `evaluation/ground_truth/expanded_adjudication_v2.jsonl`
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RAW_PROTOCOLS_PATH = ROOT / "data" / "raw" / "protocols_raw.json"
OUT_PATH = ROOT / "evaluation" / "ground_truth" / "expanded_adjudication_v2.jsonl"

# Explicit safety assertion: rule engine modules must never be loaded when building ground truth
assert "app.services.eligibility_engine" not in sys.modules
assert "app.services.criterion_parser" not in sys.modules


def _load_available_ncts() -> set[str]:
    raw = json.loads(RAW_PROTOCOLS_PATH.read_text(encoding="utf-8"))
    studies = raw if isinstance(raw, list) else raw.get("studies", list(raw.values()))
    ncts: set[str] = set()
    for s in studies:
        ps = s.get("protocolSection", s)
        nid = (ps.get("identificationModule") or {}).get("nctId")
        if nid:
            ncts.add(str(nid).upper())
    return ncts


def _cond(code: str, status: str = "PRESENT", **kw: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"code": code, "status": status}
    out.update(kw)
    return out


def _med(code: str, status: str = "PRESENT", **kw: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"code": code, "status": status}
    out.update(kw)
    return out


def _pair(
    nct_id: str,
    expected_outcome: str,
    tags: list[str],
    rationale: str,
    *,
    is_relevant_trial: bool = True,
) -> dict[str, Any]:
    return {
        "nct_id": nct_id,
        "expected_outcome": expected_outcome,
        "is_relevant_trial": is_relevant_trial,
        "challenge_tags": tags,
        "rationale": rationale,
        "adjudication_provenance": "independent_raw_ctgov_criteria_ai_assisted_non_md",
    }


def _build_vignettes() -> list[dict[str, Any]]:
    """Author 72 clinical vignettes (~336 pairs) across 8 therapeutic domains and 8 challenge types."""
    cases: list[dict[str, Any]] = []

    def add_case(
        case_id: str,
        domain: str,
        relevant_nct_ids: list[str],
        patient: dict[str, Any],
        pairs: list[dict[str, Any]],
    ) -> None:
        cases.append(
            {
                "case_id": case_id,
                "domain": domain,
                "adjudication_source": "independent_raw_ctgov_criteria_ai_assisted_non_md",
                "clinician_reviewed": False,
                "relevant_nct_ids": relevant_nct_ids,
                "patient": patient,
                "pairs": pairs,
            }
        )

    # ==========================================================================
    # DOMAIN 1: TYPE 2 DIABETES (12 vignettes)
    # Protocols used:
    # - NCT00363948: Age 20-74, T2D + metformin; Excl: T1D
    # - NCT00893425: Age >18 & <=65, CKD + T2D + proteinuria; Excl: CAD, smoking, statin, ACEi/ARB
    # - NCT01051674: Age >=18, BMI 30.0-42.0 kg/m2 + English-speaking (unsupported); Excl: Pregnancy, lactation, infection, T1D, cancer, Byetta, etc.
    # - NCT02957838: Age >=18, T2D + consent; Excl: insulin, cancer/cirrhosis/CKD, malnourishment (unsupported), anemia, pregnancy, alcohol abuse
    # - NCT00124397: T2D + total_cholesterol <6.5 mmol/L + consent; Excl: CAD/PVD, statin, contraindications/noncompliance (unsupported)
    # - NCT07924618: Age >=18, obesity, GLP-1 (semaglutide/tirzepatide) + ophtho availability (unsupported); Excl: <18, NOT receiving GLP-1
    # - NCT04639414: Age 25-75, T2D + NASH F1-F3 (unsupported) + HbA1c <=9.5%; Excl: cirrhosis, HBV/HCV, DKA, alcohol abuse, pregnancy
    # - NCT02710448: Age 18-80, T2D NOT on metformin + HbA1c >7% + stable MDRD (unsupported); Excl: >80, Child-Pugh >A
    # - NCT03615755: Age >18, T2D + DFU Wagner 3-4 (unsupported); Excl: HF, COPD, stroke, pulmonary infection
    # - NCT00629213: Age 40-70, BMI >25 & <40, FPG >5.5 & <7.8 mmol/L + IGT (unsupported); Excl: known T2D, CV event <6m
    # ==========================================================================

    # T2D-01: Clean T2D + metformin, imperial height/weight (BMI=27.8), T1D explicitly absent
    add_case(
        "EXP-T2D-01",
        "diabetes",
        ["NCT00363948", "NCT00124397"],
        {
            "demographics": {"age_years": 52, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 162, "unit": "lb"}, "height": {"value": 64, "unit": "in"}},
            "labs": {"hba1c": {"value": 8.1, "unit": "%"}, "total_cholesterol": {"value": 5.4, "unit": "mmol/L"}, "egfr": {"value": 78, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("type_2_diabetes"), _cond("type_1_diabetes", "ABSENT"), _cond("pregnancy", "ABSENT"), _cond("coronary_artery_disease", "ABSENT")],
            "medications": [_med("metformin", duration_days=365), _med("statin", "ABSENT"), _med("insulin", "ABSENT")],
            "clinical_notes": "52yo female with Type 2 diabetes mellitus on metformin monotherapy, total cholesterol 5.4 mmol/L, no T1D or CAD.",
        },
        [
            _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria", "clinical_negation"], "Age 52 in [20,74], T2D+metformin present, T1D explicitly absent."),
            _pair("NCT01051674", "INELIGIBLE", ["numerical_boundary"], "Imperial BMI ~27.8 kg/m2 is below required 30.0-42.0 kg/m2."),
            _pair("NCT00629213", "INELIGIBLE", ["conflicting_evidence"], "Known Type 2 diabetes is an explicit exclusion criterion."),
            _pair("NCT00124397", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "T2D and cholesterol <6.5 met, but protocol includes unsupported HMG-CoA contraindication & noncompliance rules."),
            _pair("NCT07390448", "INELIGIBLE", ["irrelevant_trial_candidate"], "Cross-domain breast cancer surgery trial; patient has no breast cancer.", is_relevant_trial=False),
        ],
    )

    # T2D-02: Strict lower age boundary Age=19 (fails NCT00363948 minAge 20) & Age=20 pass in T2D-03
    add_case(
        "EXP-T2D-02",
        "diabetes",
        ["NCT00363948", "NCT07924618"],
        {
            "demographics": {"age_years": 19, "sex": "MALE"},
            "vitals": {"weight": {"value": 105, "unit": "kg"}, "height": {"value": 176, "unit": "cm"}},
            "labs": {"hba1c": {"value": 8.4, "unit": "%"}},
            "conditions": [_cond("type_2_diabetes"), _cond("obesity"), _cond("type_1_diabetes", "ABSENT")],
            "medications": [_med("metformin"), _med("glp1_agonist", "PRESENT")],
            "clinical_notes": "19yo male with young-onset type 2 diabetes and obesity on metformin and semaglutide.",
        },
        [
            _pair("NCT00363948", "INELIGIBLE", ["numerical_boundary"], "Age 19 is below structured minimumAge 20 Years."),
            _pair("NCT07924618", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria", "clinical_negation"], "Age >=18, obesity, GLP-1 met; ophthalmology follow-up availability unsupported -> clinician review."),
            _pair("NCT04639414", "INELIGIBLE", ["numerical_boundary"], "Age 19 is below required 25-75 years range."),
            _pair("NCT06767618", "INELIGIBLE", ["irrelevant_trial_candidate"], "Cross-domain rheumatoid arthritis study; no RA.", is_relevant_trial=False),
        ],
    )

    # T2D-03: Exact lower age boundary Age=20 (passes NCT00363948) & HbA1c > 9.5 fails NCT04639414
    add_case(
        "EXP-T2D-03",
        "diabetes",
        ["NCT00363948", "NCT04639414"],
        {
            "demographics": {"age_years": 20, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 92, "unit": "kg"}, "height": {"value": 166, "unit": "cm"}},
            "labs": {"hba1c": {"value": 9.6, "unit": "%"}},
            "conditions": [_cond("type_2_diabetes"), _cond("type_1_diabetes", "ABSENT"), _cond("obesity"), _cond("pregnancy", "ABSENT")],
            "medications": [_med("metformin"), _med("glp1_agonist", "ABSENT")],
            "clinical_notes": "20yo female with T2D, HbA1c 9.6%, BMI 33.4, on metformin without GLP-1 agonist.",
        },
        [
            _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["numerical_boundary"], "Exact lower boundary Age=20 passes [20,74]; T2D+metformin met, T1D absent."),
            _pair("NCT04639414", "INELIGIBLE", ["numerical_boundary"], "Age 20 < 25 and HbA1c 9.6% exceeds <= 9.5%."),
            _pair("NCT07924618", "INELIGIBLE", ["clinical_negation"], "Explicitly not receiving semaglutide/tirzepatide triggers negated exclusion 'Not receiving semaglutide or tirzepatide'."),
            _pair("NCT01051674", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria", "missing_information"], "BMI 33.4 in 30-42, but English/vegan/eating-disorder & lactation criteria unsupported or missing."),
        ],
    )

    # T2D-04: Exact upper age boundary Age=74 passes NCT00363948; Age=75 tested next
    add_case(
        "EXP-T2D-04",
        "diabetes",
        ["NCT00363948", "NCT02957838"],
        {
            "demographics": {"age_years": 74, "sex": "MALE"},
            "vitals": {"weight": {"value": 78, "unit": "kg"}, "height": {"value": 172, "unit": "cm"}},
            "labs": {"hba1c": {"value": 7.9, "unit": "%"}, "total_cholesterol": {"value": 6.5, "unit": "mmol/L"}},
            "conditions": [_cond("type_2_diabetes"), _cond("type_1_diabetes", "ABSENT")],
            "medications": [_med("metformin"), _med("insulin", "PRESENT")],
            "clinical_notes": "74yo male with T2D on metformin and basal insulin, total cholesterol exactly 6.5 mmol/L.",
        },
        [
            _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["numerical_boundary"], "Exact upper boundary Age=74 passes [20,74]; T2D+metformin met, T1D absent."),
            _pair("NCT02957838", "INELIGIBLE", ["conflicting_evidence"], "Excluded by insulin-treated diabetes mellitus."),
            _pair("NCT00124397", "INELIGIBLE", ["numerical_boundary"], "Total cholesterol 6.5 mmol/L fails strict < 6.5 mmol/L inclusion."),
            _pair("NCT00893425", "INELIGIBLE", ["numerical_boundary"], "Age 74 exceeds maximumAge 65 Years."),
            _pair("NCT06528743", "INELIGIBLE", ["irrelevant_trial_candidate"], "Cross-domain NSCLC radiotherapy trial.", is_relevant_trial=False),
        ],
    )

    # T2D-05: Age=75 fails NCT00363948 upper boundary; HbA1c 9.5% passes exact <=9.5 in NCT04639414 (still unsupported NASH biopsy)
    add_case(
        "EXP-T2D-05",
        "diabetes",
        ["NCT04639414", "NCT00363948"],
        {
            "demographics": {"age_years": 75, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 80, "unit": "kg"}, "height": {"value": 162, "unit": "cm"}},
            "labs": {"hba1c": {"value": 9.5, "unit": "%"}},
            "conditions": [_cond("type_2_diabetes"), _cond("type_1_diabetes", "ABSENT"), _cond("cirrhosis", "ABSENT"), _cond("pregnancy", "ABSENT"), _cond("diabetic_ketoacidosis", "ABSENT"), _cond("hepatitis_b", "ABSENT"), _cond("hepatitis_c", "ABSENT"), _cond("substance_abuse", "ABSENT")],
            "medications": [_med("metformin")],
            "clinical_notes": "75yo female with T2D and fatty liver, HbA1c exactly 9.5%, no cirrhosis/DKA/hepatitis.",
        },
        [
            _pair("NCT00363948", "INELIGIBLE", ["numerical_boundary"], "Age 75 exceeds structured maximumAge 74 Years."),
            _pair("NCT04639414", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 75 and HbA1c 9.5% satisfy <=75 and <=9.5%, but NASH F1-F3 fibrosis biopsy requires clinician verification."),
            _pair("NCT01051674", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "BMI 30.48 within 30-42 kg/m2, but unsupported lifestyle/eating-disorder criteria require review."),
            _pair("NCT00382785", "INELIGIBLE", ["irrelevant_trial_candidate"], "Cross-domain breast cancer support group.", is_relevant_trial=False),
        ],
    )

    # T2D-06: Missing T1D status -> INSUFFICIENT_EVIDENCE on NCT00363948; active cirrhosis excludes NCT04639414 & NCT02957838
    add_case(
        "EXP-T2D-06",
        "diabetes",
        ["NCT00363948", "NCT04639414", "NCT02957838"],
        {
            "demographics": {"age_years": 58, "sex": "MALE"},
            "labs": {"hba1c": {"value": 8.0, "unit": "%"}},
            "conditions": [_cond("type_2_diabetes"), _cond("cirrhosis")],
            "medications": [_med("metformin")],
            "clinical_notes": "58yo male with T2D and liver cirrhosis on metformin; T1D status not explicitly documented.",
        },
        [
            _pair("NCT00363948", "INSUFFICIENT_EVIDENCE", ["missing_information"], "Type 1 diabetes exclusion is undocumented; cannot assume negative."),
            _pair("NCT04639414", "INELIGIBLE", ["conflicting_evidence"], "Liver cirrhosis is an explicit exclusion criterion."),
            _pair("NCT02957838", "INELIGIBLE", ["conflicting_evidence"], "Severe wasting disease / liver cirrhosis is an explicit exclusion."),
            _pair("NCT03285074", "INELIGIBLE", ["conflicting_evidence"], "Liver cirrhosis explicitly excluded in CKD trial.", is_relevant_trial=False),
        ],
    )

    # T2D-07: Conflicting T2D + T1D documented -> INELIGIBLE on NCT00363948 & NCT01051674
    add_case(
        "EXP-T2D-07",
        "diabetes",
        ["NCT00363948", "NCT01051674"],
        {
            "demographics": {"age_years": 44, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 98, "unit": "kg"}, "height": {"value": 165, "unit": "cm"}},
            "labs": {"hba1c": {"value": 8.7, "unit": "%"}},
            "conditions": [_cond("type_2_diabetes"), _cond("type_1_diabetes"), _cond("pregnancy", "ABSENT")],
            "medications": [_med("metformin")],
            "clinical_notes": "44yo female with overlapping chart coding for both Type 2 and Type 1 diabetes, BMI 36.0.",
        },
        [
            _pair("NCT00363948", "INELIGIBLE", ["conflicting_evidence"], "Documented Type 1 diabetes triggers exclusion despite T2D + metformin."),
            _pair("NCT01051674", "INELIGIBLE", ["conflicting_evidence"], "Type 1 diabetes explicitly excluded despite BMI 36.0 in 30-42."),
            _pair("NCT00629213", "INELIGIBLE", ["conflicting_evidence"], "Known T2D excluded."),
            _pair("NCT01287325", "INELIGIBLE", ["irrelevant_trial_candidate"], "Cross-domain COPD cough trial.", is_relevant_trial=False),
        ],
    )

    # T2D-08: T2D NOT on metformin with HbA1c 7.0% vs 7.1% (NCT02710448 strict HbA1c > 7%)
    add_case(
        "EXP-T2D-08",
        "diabetes",
        ["NCT02710448", "NCT00363948"],
        {
            "demographics": {"age_years": 61, "sex": "MALE"},
            "labs": {"hba1c": {"value": 7.0, "unit": "%"}, "egfr": {"value": 42, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("type_2_diabetes"), _cond("chronic_kidney_disease"), _cond("type_1_diabetes", "ABSENT")],
            "medications": [_med("metformin", "ABSENT")],
            "clinical_notes": "61yo male with T2D and CKD not treated with metformin, HbA1c exactly 7.0%.",
        },
        [
            _pair("NCT00363948", "INELIGIBLE", ["clinical_negation"], "Metformin explicitly ABSENT fails 'metformin as monotherapy' inclusion."),
            _pair("NCT02710448", "INELIGIBLE", ["numerical_boundary", "clinical_negation"], "HbA1c 7.0% fails strict HbA1c > 7% inclusion."),
            _pair("NCT03615755", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria", "missing_information"], "T2D and age >18 met, but DFU Wagner 3-4 unsupported and HF/COPD/stroke undocumented."),
            _pair("NCT01866150", "INELIGIBLE", ["irrelevant_trial_candidate"], "Cross-domain rheumatoid arthritis chart review.", is_relevant_trial=False),
        ],
    )

    # T2D-09: T2D with diabetic foot ulcer risk + heart failure exclusion on NCT03615755; DKA history excludes NCT04639414
    add_case(
        "EXP-T2D-09",
        "diabetes",
        ["NCT03615755", "NCT04639414"],
        {
            "demographics": {"age_years": 66, "sex": "MALE"},
            "labs": {"hba1c": {"value": 8.9, "unit": "%"}},
            "conditions": [_cond("type_2_diabetes"), _cond("heart_failure"), _cond("diabetic_ketoacidosis"), _cond("type_1_diabetes", "ABSENT")],
            "medications": [_med("metformin")],
            "clinical_notes": "66yo male with T2D, prior DKA, and heart failure on metformin.",
        },
        [
            _pair("NCT03615755", "INELIGIBLE", ["conflicting_evidence"], "Heart failure explicitly excluded in HBOT DFU protocol."),
            _pair("NCT04639414", "INELIGIBLE", ["conflicting_evidence"], "History of diabetic ketoacidosis explicitly excluded."),
            _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 66 in [20,74], T2D+metformin met, T1D explicitly absent."),
            _pair("NCT05122793", "INELIGIBLE", ["conflicting_evidence"], "Previously diagnosed Heart Failure explicitly excluded in HerzCheck."),
        ],
    )

    # T2D-10: BMI upper boundary 42.1 kg/m2 (fails NCT01051674) + active pregnancy exclusion across trials
    add_case(
        "EXP-T2D-10",
        "diabetes",
        ["NCT01051674", "NCT04639414", "NCT02957838"],
        {
            "demographics": {"age_years": 33, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 115, "unit": "kg"}, "height": {"value": 165, "unit": "cm"}},
            "labs": {"hba1c": {"value": 7.6, "unit": "%"}},
            "conditions": [_cond("type_2_diabetes"), _cond("obesity"), _cond("pregnancy"), _cond("type_1_diabetes", "ABSENT")],
            "medications": [_med("metformin")],
            "clinical_notes": "33yo pregnant female with T2D and BMI 42.24 kg/m2 on metformin.",
        },
        [
            _pair("NCT01051674", "INELIGIBLE", ["numerical_boundary", "conflicting_evidence"], "BMI 42.24 > 42.0 kg/m2 and pregnancy excluded."),
            _pair("NCT04639414", "INELIGIBLE", ["conflicting_evidence"], "Pregnancy explicitly excluded."),
            _pair("NCT02957838", "INELIGIBLE", ["conflicting_evidence"], "Pregnancy explicitly excluded."),
            _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "NCT00363948 protocol only checks age 20-74, T2D+metformin, and T1D exclusion (pregnancy not listed in CT.gov criteria)."),
        ],
    )

    # T2D-11: Pre-diabetes / metabolic syndrome (NO T2D!) with exact FPG mmol/L conversion (115 mg/dL = 6.38 mmol/L)
    add_case(
        "EXP-T2D-11",
        "diabetes",
        ["NCT00629213", "NCT01051674"],
        {
            "demographics": {"age_years": 53, "sex": "MALE"},
            "vitals": {"weight": {"value": 98, "unit": "kg"}, "height": {"value": 178, "unit": "cm"}},
            "labs": {"fpg": {"value": 6.4, "unit": "mmol/L"}},
            "conditions": [_cond("type_2_diabetes", "ABSENT"), _cond("obesity"), _cond("type_1_diabetes", "ABSENT"), _cond("pregnancy", "ABSENT")],
            "medications": [],
            "clinical_notes": "53yo male with metabolic syndrome and impaired glucose tolerance, BMI 30.9, FPG 6.4 mmol/L, no known T2D.",
        },
        [
            _pair("NCT00629213", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 53, BMI 30.9, FPG 6.4 mmol/L (115 mg/dL) met and T2D absent, but IGT/OGTT & CV 6m exclusions need verification."),
            _pair("NCT00363948", "INELIGIBLE", ["clinical_negation"], "Type 2 diabetes explicitly ABSENT fails T2D inclusion."),
            _pair("NCT01051674", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria", "missing_information"], "BMI 30.9 in 30-42, but English/vegan/infection/cancer rules unsupported or missing."),
            _pair("NCT00893425", "INELIGIBLE", ["clinical_negation"], "T2D explicitly ABSENT fails diabetic nephropathy trial."),
        ],
    )

    # T2D-12: Missing BMI & missing HbA1c & missing metformin -> abstention everywhere relevant
    add_case(
        "EXP-T2D-12",
        "diabetes",
        ["NCT00363948", "NCT01051674", "NCT00124397"],
        {
            "demographics": {"age_years": 49, "sex": "MALE"},
            "labs": {},
            "conditions": [_cond("type_2_diabetes")],
            "medications": [],
            "clinical_notes": "49yo male with newly referred type 2 diabetes; labs, BMI, and medication list not yet received.",
        },
        [
            _pair("NCT00363948", "INSUFFICIENT_EVIDENCE", ["missing_information"], "Metformin status and T1D exclusion undocumented."),
            _pair("NCT01051674", "INSUFFICIENT_EVIDENCE", ["missing_information"], "BMI missing and exclusions undocumented."),
            _pair("NCT00124397", "INSUFFICIENT_EVIDENCE", ["missing_information"], "Total cholesterol missing and CAD/statin exclusions undocumented."),
            _pair("NCT07390448", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female-only breast cancer trial; patient is MALE.", is_relevant_trial=False),
        ],
    )

    # ==========================================================================
    # DOMAIN 2: HEART FAILURE & CARDIOVASCULAR (9 vignettes)
    # Protocols:
    # - NCT05122793: Age 40-69, Smoking+hyperlipidemia+hypertension+obesity+diabetes+CKD+health insurance(unsup); Excl: Heart failure, MRI-excl(unsup)
    # - NCT04966104: Age >=18, HF NYHA II-IV >=3m + LVEF (unsup); Excl: LVAD/transplant, dementia/psychosis, valvular/right HF
    # - NCT02099448: Age 18-80, elective cardiac cath (unsup); Excl: HR <60 or >100, valvular disease, AFib, hemodynamic instability, PCI
    # - NCT05377190: Age >=18, HF diagnostic + NYHA 2+ / app (unsup); Excl: alcohol/drug abuse, dialysis, cirrhosis, pregnancy
    # - NCT01235182: Age >=18, acute dyspnea (unsup); Excl: <18, renal insufficiency/CKD, carcinoma, etc.
    # - NCT05320276: Age >=18, ED visit + T2D/asthma/HF + Francophone (unsup); Excl: dementia, guardianship
    # ==========================================================================

    add_case(
        "EXP-HF-01",
        "heart_failure",
        ["NCT04966104", "NCT05377190", "NCT02099448"],
        {
            "demographics": {"age_years": 64, "sex": "MALE"},
            "labs": {"lvef": {"value": 34, "unit": "%"}, "egfr": {"value": 62, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("heart_failure", duration_days=400), _cond("atrial_fibrillation", "ABSENT"), _cond("cirrhosis", "ABSENT"), _cond("substance_abuse", "ABSENT"), _cond("pregnancy", "ABSENT"), _cond("chronic_kidney_disease", "ABSENT")],
            "medications": [_med("ace_inhibitor_arb", duration_days=180), _med("beta_blocker", duration_days=180)],
            "clinical_notes": "64yo male with chronic HFrEF (LVEF 34%) for >1 year on GDMT, no AFib/cirrhosis/CKD.",
        },
        [
            _pair("NCT04966104", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "HF and LVEF <=40% met, but NYHA II-IV, CCS therapy compliance, and 1-month stability require clinician review."),
            _pair("NCT05377190", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "HF present and major exclusions absent, but mobile app & clinic follow-up criteria unsupported."),
            _pair("NCT05122793", "INELIGIBLE", ["conflicting_evidence"], "Previously diagnosed Heart Failure explicitly excluded in HerzCheck early-detection study."),
            _pair("NCT02099448", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age 64 in 18-80 and AFib absent, but elective cardiac cath & HR criteria unsupported."),
            _pair("NCT00382785", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female-only breast cancer trial; patient is MALE.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-HF-02",
        "heart_failure",
        ["NCT02099448", "NCT05377190"],
        {
            "demographics": {"age_years": 68, "sex": "FEMALE"},
            "labs": {"lvef": {"value": 38, "unit": "%"}},
            "conditions": [_cond("heart_failure", duration_days=200), _cond("atrial_fibrillation"), _cond("cirrhosis"), _cond("pregnancy", "ABSENT")],
            "medications": [_med("beta_blocker"), _med("anticoagulant")],
            "clinical_notes": "68yo female with HFrEF, persistent atrial fibrillation, and decompensated liver cirrhosis.",
        },
        [
            _pair("NCT02099448", "INELIGIBLE", ["conflicting_evidence"], "Atrial fibrillation explicitly excluded."),
            _pair("NCT05377190", "INELIGIBLE", ["conflicting_evidence"], "Severe chronic cirrhosis explicitly excluded."),
            _pair("NCT05122793", "INELIGIBLE", ["conflicting_evidence"], "Previously diagnosed Heart Failure explicitly excluded."),
            _pair("NCT04752150", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "Anticoagulant therapy excluded & cross-domain breast mastectomy study.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-HF-03",
        "heart_failure",
        ["NCT05122793", "NCT02099448"],
        {
            "demographics": {"age_years": 57, "sex": "MALE"},
            "vitals": {"weight": {"value": 98, "unit": "kg"}, "height": {"value": 175, "unit": "cm"}},
            "labs": {"egfr": {"value": 52, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("smoking"), _cond("hyperlipidemia"), _cond("hypertension"), _cond("obesity"), _cond("type_2_diabetes"), _cond("chronic_kidney_disease"), _cond("heart_failure", "ABSENT")],
            "medications": [_med("statin")],
            "clinical_notes": "57yo male smoker with hypertension, hypercholesterolemia, obesity, T2D, and CKD; explicitly no heart failure.",
        },
        [
            _pair("NCT05122793", "INSUFFICIENT_EVIDENCE", ["compound_criteria", "unsupported_criteria", "clinical_negation"], "All 6 clinical risk factors present and HF explicitly absent, but health insurance & MRI-exclusion criteria unsupported."),
            _pair("NCT01235182", "INELIGIBLE", ["conflicting_evidence"], "History of renal insufficiency/CKD is explicitly excluded."),
            _pair("NCT04966104", "INELIGIBLE", ["clinical_negation"], "Heart failure explicitly ABSENT fails HF inclusion."),
            _pair("NCT00893425", "INELIGIBLE", ["conflicting_evidence"], "Smoking and statin therapy explicitly excluded."),
        ],
    )

    add_case(
        "EXP-HF-04",
        "heart_failure",
        ["NCT05122793", "NCT02099448"],
        {
            "demographics": {"age_years": 70, "sex": "FEMALE"},
            "conditions": [_cond("hypertension"), _cond("hyperlipidemia"), _cond("heart_failure", "ABSENT")],
            "medications": [],
            "clinical_notes": "70yo female with hypertension and hyperlipidemia, no heart failure.",
        },
        [
            _pair("NCT05122793", "INELIGIBLE", ["numerical_boundary"], "Age 70 exceeds maximumAge 69 Years."),
            _pair("NCT02099448", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Age 70 in 18-80, but AFib/valvular/HR and cath criteria undocumented/unsupported."),
            _pair("NCT04966104", "INELIGIBLE", ["clinical_negation"], "Heart failure explicitly ABSENT."),
            _pair("NCT03340740", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "Pediatric asthma trial maxAge 20.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-HF-05",
        "heart_failure",
        ["NCT02099448", "NCT04966104"],
        {
            "demographics": {"age_years": 81, "sex": "MALE"},
            "labs": {"lvef": {"value": 45, "unit": "%"}},
            "conditions": [_cond("heart_failure", duration_days=120), _cond("atrial_fibrillation", "ABSENT")],
            "medications": [_med("beta_blocker")],
            "clinical_notes": "81yo male with HFmrEF (LVEF 45%) for 4 months, no AFib.",
        },
        [
            _pair("NCT02099448", "INELIGIBLE", ["numerical_boundary"], "Age 81 exceeds maximumAge 80 Years."),
            _pair("NCT04966104", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria", "numerical_boundary"], "Age >=18 and HF >=3m met, but NYHA class and comorbidities unsupported."),
            _pair("NCT05122793", "INELIGIBLE", ["numerical_boundary", "conflicting_evidence"], "Age 81 > 69 and HF excluded."),
            _pair("NCT07446504", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "RA study maxAge 70.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-HF-06",
        "heart_failure",
        ["NCT05377190", "NCT04966104"],
        {
            "demographics": {"age_years": 39, "sex": "FEMALE"},
            "labs": {"lvef": {"value": 30, "unit": "%"}},
            "conditions": [_cond("heart_failure", duration_days=150), _cond("pregnancy")],
            "medications": [],
            "clinical_notes": "39yo pregnant female with peripartum cardiomyopathy / HFrEF (LVEF 30%).",
        },
        [
            _pair("NCT05377190", "INELIGIBLE", ["conflicting_evidence"], "Pregnancy explicitly excluded."),
            _pair("NCT05122793", "INELIGIBLE", ["numerical_boundary", "conflicting_evidence"], "Age 39 < 40 and HF excluded."),
            _pair("NCT04966104", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age >=18 and HF present, but NYHA/valvular/stability criteria require clinician verification."),
            _pair("NCT01287325", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "COPD trial excluding congestive heart failure.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-HF-07",
        "heart_failure",
        ["NCT05377190", "NCT05320276"],
        {
            "demographics": {"age_years": 55, "sex": "MALE"},
            "labs": {"lvef": {"value": 55, "unit": "%"}},
            "conditions": [_cond("heart_failure", duration_days=45), _cond("substance_abuse"), _cond("hemodialysis")],
            "medications": [],
            "clinical_notes": "55yo male with HFpEF (45 days duration), active substance abuse, and on hemodialysis.",
        },
        [
            _pair("NCT05377190", "INELIGIBLE", ["conflicting_evidence"], "Alcohol/drug abuse and dialysis explicitly excluded."),
            _pair("NCT04966104", "INELIGIBLE", ["numerical_boundary"], "HF duration 45 days fails '>= 3 months' (~91 days) requirement."),
            _pair("NCT05320276", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age >=18 and HF met, but ED visit / Francophone / Ile-de-France criteria unsupported."),
            _pair("NCT01057797", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "COPD exercise trial excluding CHF and substance abuse.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-HF-08",
        "heart_failure",
        ["NCT01235182", "NCT05320276"],
        {
            "demographics": {"age_years": 17, "sex": "MALE"},
            "conditions": [_cond("heart_failure"), _cond("asthma")],
            "medications": [],
            "clinical_notes": "17yo adolescent male presenting with acute dyspnea, heart failure, and asthma.",
        },
        [
            _pair("NCT01235182", "INELIGIBLE", ["numerical_boundary"], "Age 17 triggers 'age < 18 years' exclusion and fails minimumAge 18."),
            _pair("NCT05320276", "INELIGIBLE", ["numerical_boundary"], "Age 17 fails >= 18 years inclusion."),
            _pair("NCT04966104", "INELIGIBLE", ["numerical_boundary"], "Age 17 fails >= 18 years inclusion."),
            _pair("NCT00252135", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 17 passes asthma minAge 12, but aeroallergen reactivity & exclusions unsupported/missing."),
        ],
    )

    add_case(
        "EXP-HF-09",
        "heart_failure",
        ["NCT04966104", "NCT05377190"],
        {
            "demographics": {"age_years": 61, "sex": "FEMALE"},
            "labs": {},
            "conditions": [_cond("heart_failure")],
            "medications": [],
            "clinical_notes": "61yo female with heart failure; LVEF, onset duration, and comorbidity history missing.",
        },
        [
            _pair("NCT04966104", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Missing LVEF, HF duration, and NYHA class."),
            _pair("NCT05377190", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Missing dialysis/cirrhosis/pregnancy/substance abuse history."),
            _pair("NCT05122793", "INELIGIBLE", ["conflicting_evidence"], "Previously diagnosed Heart Failure explicitly excluded."),
            _pair("NCT00363948", "INSUFFICIENT_EVIDENCE", ["missing_information"], "T2D/metformin/T1D undocumented; cannot assume eligible or ineligible.", is_relevant_trial=False),
        ],
    )

    # ==========================================================================
    # DOMAIN 3: NON-SMALL CELL LUNG CANCER (9 vignettes)
    # Protocols:
    # - NCT01827852: Age >=18, NSCLC; Excl: Avastin contraindications (unsupported)
    # - NCT06528743: Age >=18, NSCLC, Stage 2-4 (unsup), WHO/ECOG 0-2, consent; Excl: ILD, VEGFR, prior thoracic RT
    # - NCT06228508: Age >18 (strict >!), bronchoscopy referral (unsup), consent, national insurance (unsup); Excl: refusal, legal protection
    # - NCT05933876: Age >=18, breast/prostate/lung/colorectal cancer, up to 5 mets (unsup), ECOG 0-1; Excl: skin cancer, prior RT, vascular collagen, pregnancy/lactation
    # - NCT06528418: Age 18-100, CT imaging (unsup), consent; Excl: pregnancy, non-lung cancer, transplant, diabetes/hyperlipidemia, researcher deems unsuitable
    # ==========================================================================

    add_case(
        "EXP-NSCLC-01",
        "nsclc",
        ["NCT01827852", "NCT06528743", "NCT05933876"],
        {
            "demographics": {"age_years": 63, "sex": "MALE"},
            "labs": {"ecog": {"value": 1, "unit": "score"}, "egfr": {"value": 76, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("nsclc"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT"), _cond("type_2_diabetes", "ABSENT"), _cond("hyperlipidemia", "ABSENT")],
            "medications": [],
            "clinical_notes": "63yo male with histologically confirmed non-small cell lung cancer, ECOG 1, no diabetes or hyperlipidemia.",
        },
        [
            _pair("NCT01827852", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age >=18 and NSCLC met, but Avastin SmPC contraindications unsupported -> review."),
            _pair("NCT06528743", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age >=18, NSCLC, ECOG 1 (0-2) met, but Stage 2-4 & ILD/VEGFR exclusions require clinician verification."),
            _pair("NCT05933876", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age >=18, ECOG 1, pregnancy/lactation absent, but <=5 oligometastases & prior RT unsupported."),
            _pair("NCT06228508", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 63 > 18 met, but bronchoscopy referral & national insurance unsupported."),
            _pair("NCT00363948", "INELIGIBLE", ["irrelevant_trial_candidate", "clinical_negation"], "Cross-domain T2D trial; T2D explicitly ABSENT.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-NSCLC-02",
        "nsclc",
        ["NCT06228508", "NCT01827852", "NCT06528743"],
        {
            "demographics": {"age_years": 18, "sex": "FEMALE"},
            "labs": {"ecog": {"value": 1, "unit": "score"}},
            "conditions": [_cond("nsclc"), _cond("pregnancy", "ABSENT")],
            "medications": [],
            "clinical_notes": "18yo female with non-small cell lung cancer, ECOG 1.",
        },
        [
            _pair("NCT06228508", "INELIGIBLE", ["numerical_boundary"], "Age 18 fails strict 'Age > 18 years' inclusion criterion."),
            _pair("NCT01827852", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 18 passes >= 18, NSCLC met, but Avastin SmPC contraindications require clinician review."),
            _pair("NCT06528743", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 18 passes >= 18, ECOG 1 passes 0-2, Stage/ILD require review."),
            _pair("NCT00382785", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "Breast cancer minAge 21.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-NSCLC-03",
        "nsclc",
        ["NCT05933876", "NCT06528743"],
        {
            "demographics": {"age_years": 69, "sex": "MALE"},
            "labs": {"ecog": {"value": 2, "unit": "score"}},
            "conditions": [_cond("nsclc"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT")],
            "medications": [],
            "clinical_notes": "69yo male with stage III NSCLC and ECOG performance status 2.",
        },
        [
            _pair("NCT05933876", "INELIGIBLE", ["numerical_boundary"], "ECOG 2 fails ECOG 0 or 1 inclusion."),
            _pair("NCT06528743", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "ECOG 2 passes WHO 0-2, but Stage 2-4 & ILD/VEGFR exclusions require clinician verification."),
            _pair("NCT01287325", "INELIGIBLE", ["conflicting_evidence"], "COPD trial excludes history of lung cancer.", is_relevant_trial=False),
            _pair("NCT01051674", "INELIGIBLE", ["irrelevant_trial_candidate"], "Active cancer excluded.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-NSCLC-04",
        "nsclc",
        ["NCT06528743", "NCT05933876"],
        {
            "demographics": {"age_years": 71, "sex": "FEMALE"},
            "labs": {"ecog": {"value": 3, "unit": "score"}},
            "conditions": [_cond("nsclc"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT")],
            "medications": [],
            "clinical_notes": "71yo female with advanced NSCLC and poor ECOG performance status 3.",
        },
        [
            _pair("NCT06528743", "INELIGIBLE", ["numerical_boundary"], "ECOG 3 fails WHO performance score 0-2."),
            _pair("NCT05933876", "INELIGIBLE", ["numerical_boundary"], "ECOG 3 fails ECOG 0-1."),
            _pair("NCT01827852", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "No ECOG numeric cutoff in NCT01827852; Avastin contraindications unsupported."),
            _pair("NCT07390448", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "Age 71 > 60 maxAge in breast surgery trial.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-NSCLC-05",
        "nsclc",
        ["NCT06528418", "NCT05933876"],
        {
            "demographics": {"age_years": 59, "sex": "MALE"},
            "labs": {"ecog": {"value": 0, "unit": "score"}},
            "conditions": [_cond("nsclc"), _cond("type_2_diabetes"), _cond("hyperlipidemia"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT")],
            "medications": [_med("metformin")],
            "clinical_notes": "59yo male with NSCLC plus comorbid Type 2 diabetes and hyperlipidemia, ECOG 0.",
        },
        [
            _pair("NCT06528418", "INELIGIBLE", ["conflicting_evidence"], "Metabolic diseases (diabetes, hyperlipidemia) explicitly excluded in exhaled breath VOC study."),
            _pair("NCT05933876", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age >=18, ECOG 0 met; oligometastases & prior RT require review."),
            _pair("NCT06528743", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age >=18, NSCLC, ECOG 0 met; Stage/ILD require review."),
            _pair("NCT07446504", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "History of cancer excluded in RA study.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-NSCLC-06",
        "nsclc",
        ["NCT05933876", "NCT06528418"],
        {
            "demographics": {"age_years": 34, "sex": "FEMALE"},
            "labs": {"ecog": {"value": 0, "unit": "score"}},
            "conditions": [_cond("nsclc"), _cond("pregnancy")],
            "medications": [],
            "clinical_notes": "34yo pregnant female with newly diagnosed NSCLC, ECOG 0.",
        },
        [
            _pair("NCT05933876", "INELIGIBLE", ["conflicting_evidence"], "Pregnancy explicitly excluded."),
            _pair("NCT06528418", "INELIGIBLE", ["conflicting_evidence"], "Pregnant women explicitly excluded."),
            _pair("NCT01827852", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Pregnancy not explicitly parsed in NCT01827852 text; SmPC contraindications unsupported -> review."),
            _pair("NCT03285074", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "Pregnancy excluded in CKD trial.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-NSCLC-07",
        "nsclc",
        ["NCT01827852", "NCT06528743"],
        {
            "demographics": {"age_years": 61, "sex": "MALE"},
            "labs": {"ecog": {"value": 1, "unit": "score"}},
            "conditions": [_cond("nsclc", "ABSENT"), _cond("copd"), _cond("malignancy", "ABSENT")],
            "medications": [],
            "clinical_notes": "61yo male with COPD and benign pulmonary nodule; NSCLC explicitly ruled out.",
        },
        [
            _pair("NCT01827852", "INELIGIBLE", ["clinical_negation"], "NSCLC explicitly ABSENT fails NSCLC inclusion."),
            _pair("NCT06528743", "INELIGIBLE", ["clinical_negation"], "NSCLC explicitly ABSENT fails NSCLC inclusion."),
            _pair("NCT01287325", "INSUFFICIENT_EVIDENCE", ["missing_information"], "COPD present, but FEV1 and FEV1/FVC spirometry missing."),
            _pair("NCT05933876", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Primary breast/prostate/colorectal/lung confirmation & oligometastases unsupported/missing."),
        ],
    )

    add_case(
        "EXP-NSCLC-08",
        "nsclc",
        ["NCT06528743", "NCT05933876"],
        {
            "demographics": {"age_years": 58, "sex": "FEMALE"},
            "labs": {},
            "conditions": [_cond("nsclc")],
            "medications": [],
            "clinical_notes": "58yo female with NSCLC; ECOG performance status and pregnancy status undocumented.",
        },
        [
            _pair("NCT06528743", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "ECOG/WHO performance score missing and Stage/ILD unsupported."),
            _pair("NCT05933876", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "ECOG missing and pregnancy/lactation undocumented."),
            _pair("NCT06528418", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Pregnancy, diabetes, and CT imaging criteria undocumented/unsupported."),
            _pair("NCT00893425", "INSUFFICIENT_EVIDENCE", ["missing_information"], "Cross-domain CKD/T2D criteria undocumented.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-NSCLC-09",
        "nsclc",
        ["NCT01827852", "NCT06228508"],
        {
            "demographics": {"age_years": 17, "sex": "MALE"},
            "labs": {"ecog": {"value": 0, "unit": "score"}},
            "conditions": [_cond("nsclc")],
            "medications": [],
            "clinical_notes": "17yo adolescent male with rare pediatric NSCLC, ECOG 0.",
        },
        [
            _pair("NCT01827852", "INELIGIBLE", ["numerical_boundary"], "Age 17 fails >= 18 years."),
            _pair("NCT06228508", "INELIGIBLE", ["numerical_boundary"], "Age 17 fails > 18 years."),
            _pair("NCT06528743", "INELIGIBLE", ["numerical_boundary"], "Age 17 fails >= 18 years."),
            _pair("NCT05933876", "INELIGIBLE", ["numerical_boundary"], "Age 17 fails >= 18 years."),
        ],
    )

    # ==========================================================================
    # DOMAIN 4: BREAST CANCER (9 vignettes)
    # Protocols:
    # - NCT07390448: FEMALE, Age 18-60, Breast cancer, BMI >20 and <35 (strict!), ASA II-III (unsup), elective surgery (unsup); Excl: <18 or >65, BMI <20 & >35, pregnancy/lactation
    # - NCT00382785: FEMALE, Age >=21, Breast cancer, English/internet (unsup); Excl: Male, NOT diagnosed with breast cancer, <21
    # - NCT04752150: FEMALE, Age 18-65, ASA I-II + mastectomy (unsup); Excl: anticoagulant, severe allergy, opioid, skin infection, pregnancy/lactation
    # - NCT01279018: FEMALE, Age 18-80, Breast cancer in Denmark 2007-2008 (unsup), No recurrent cancer; Excl: bilateral/same-side surgery, recurrent/metastatic
    # - NCT07702708: FEMALE, Age >=18, Breast cancer, HR+/HER2- (unsup), ECOG 0-1, consent; Excl: prior systemic therapy, M1, investigator judgment (unsup)
    # - NCT00702858: FEMALE, Age >=18, Postmenopausal breast cancer + AIT (unsup); Excl: RA, fibromyalgia, bone mets
    # ==========================================================================

    add_case(
        "EXP-BC-01",
        "breast_cancer",
        ["NCT07390448", "NCT07702708", "NCT00382785"],
        {
            "demographics": {"age_years": 48, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 145, "unit": "lb"}, "height": {"value": 65, "unit": "in"}},
            "labs": {"ecog": {"value": 0, "unit": "score"}},
            "conditions": [_cond("breast_cancer"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT"), _cond("rheumatoid_arthritis", "ABSENT")],
            "medications": [_med("anticoagulant", "ABSENT")],
            "clinical_notes": "48yo female with primary breast cancer, BMI 24.1 kg/m2, ECOG 0, non-pregnant, not on anticoagulants.",
        },
        [
            _pair("NCT07390448", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "FEMALE, Age 48, BMI 24.1 in (20,35), pregnancy/lactation absent; ASA II-III & elective surgery unsupported."),
            _pair("NCT07702708", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "FEMALE, Age 48, breast cancer, ECOG 0 met; HR+/HER2- IHC/FISH, DCE-MRI & investigator judgment unsupported."),
            _pair("NCT00382785", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "FEMALE, Age >=21, breast cancer met; English/internet & support-group membership unsupported."),
            _pair("NCT04752150", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "FEMALE, Age 48, anticoagulant/pregnancy/lactation absent; ASA I-II & mastectomy unsupported."),
            _pair("NCT00363948", "INSUFFICIENT_EVIDENCE", ["missing_information"], "Cross-domain T2D study; T2D status undocumented.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-BC-02",
        "breast_cancer",
        ["NCT07390448", "NCT00382785"],
        {
            "demographics": {"age_years": 45, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 51.2, "unit": "kg"}, "height": {"value": 160, "unit": "cm"}},
            "conditions": [_cond("breast_cancer"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT")],
            "medications": [],
            "clinical_notes": "45yo female with breast cancer and BMI exactly 20.0 kg/m2.",
        },
        [
            _pair("NCT07390448", "INELIGIBLE", ["numerical_boundary"], "BMI 20.0 kg/m2 fails strict BMI > 20 kg/m2 inclusion."),
            _pair("NCT00382785", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "FEMALE, Age >=21, breast cancer met; internet/English unsupported."),
            _pair("NCT01051674", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "BMI 20.0 below 30-42.", is_relevant_trial=False),
            _pair("NCT00629213", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "BMI 20.0 below >25.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-BC-03",
        "breast_cancer",
        ["NCT07390448", "NCT04752150"],
        {
            "demographics": {"age_years": 52, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 89.6, "unit": "kg"}, "height": {"value": 160, "unit": "cm"}},
            "conditions": [_cond("breast_cancer"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT")],
            "medications": [_med("anticoagulant")],
            "clinical_notes": "52yo female with breast cancer, BMI exactly 35.0 kg/m2, on apixaban anticoagulation.",
        },
        [
            _pair("NCT07390448", "INELIGIBLE", ["numerical_boundary"], "BMI 35.0 kg/m2 fails strict BMI < 35 kg/m2 inclusion."),
            _pair("NCT04752150", "INELIGIBLE", ["conflicting_evidence"], "Receiving anticoagulant treatment explicitly excluded."),
            _pair("NCT07702708", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "ECOG missing and HR+/HER2- unsupported."),
            _pair("NCT01580423", "INELIGIBLE", ["irrelevant_trial_candidate"], "COPD study; no COPD.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-BC-04",
        "breast_cancer",
        ["NCT07390448", "NCT00382785", "NCT07702708"],
        {
            "demographics": {"age_years": 54, "sex": "MALE"},
            "vitals": {"weight": {"value": 80, "unit": "kg"}, "height": {"value": 175, "unit": "cm"}},
            "labs": {"ecog": {"value": 0, "unit": "score"}},
            "conditions": [_cond("breast_cancer")],
            "medications": [],
            "clinical_notes": "54yo male with male breast carcinoma, BMI 26.1, ECOG 0.",
        },
        [
            _pair("NCT07390448", "INELIGIBLE", ["conflicting_evidence"], "Protocol sex eligibility is FEMALE only."),
            _pair("NCT00382785", "INELIGIBLE", ["conflicting_evidence"], "Male explicitly excluded."),
            _pair("NCT07702708", "INELIGIBLE", ["conflicting_evidence"], "Protocol sex eligibility is FEMALE only."),
            _pair("NCT04752150", "INELIGIBLE", ["conflicting_evidence"], "Protocol sex eligibility is FEMALE only."),
            _pair("NCT05933876", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Sex=ALL, Age >=18, ECOG 0 met; oligometastases unsupported."),
        ],
    )

    add_case(
        "EXP-BC-05",
        "breast_cancer",
        ["NCT07390448", "NCT04752150", "NCT01279018"],
        {
            "demographics": {"age_years": 63, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 68, "unit": "kg"}, "height": {"value": 165, "unit": "cm"}},
            "labs": {"ecog": {"value": 2, "unit": "score"}},
            "conditions": [_cond("breast_cancer"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT")],
            "medications": [],
            "clinical_notes": "63yo female with breast cancer, BMI 25.0, ECOG 2.",
        },
        [
            _pair("NCT07390448", "INELIGIBLE", ["numerical_boundary"], "Age 63 exceeds maximumAge 60 Years."),
            _pair("NCT07702708", "INELIGIBLE", ["numerical_boundary"], "ECOG 2 fails ECOG 0 or 1 inclusion."),
            _pair("NCT04752150", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "missing_information", "unsupported_criteria"], "Age 63 passes <=65, but anticoagulant/ASA/mastectomy missing or unsupported."),
            _pair("NCT01279018", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age 63 in 18-80, female, breast cancer; Denmark 2007-2008 cohort & recurrence criteria unsupported."),
        ],
    )

    add_case(
        "EXP-BC-06",
        "breast_cancer",
        ["NCT00382785", "NCT07390448"],
        {
            "demographics": {"age_years": 20, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 64, "unit": "kg"}, "height": {"value": 165, "unit": "cm"}},
            "conditions": [_cond("breast_cancer"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT")],
            "medications": [],
            "clinical_notes": "20yo female with early-onset breast cancer, BMI 23.5.",
        },
        [
            _pair("NCT00382785", "INELIGIBLE", ["numerical_boundary"], "Age 20 fails minimumAge 21 Years."),
            _pair("NCT07390448", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 20 in [18,60], BMI 23.5 in (20,35), female; ASA class & surgery unsupported."),
            _pair("NCT04639414", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "T2D NASH minAge 25.", is_relevant_trial=False),
            _pair("NCT01378520", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "COPD minAge 50.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-BC-07",
        "breast_cancer",
        ["NCT00702858", "NCT07390448"],
        {
            "demographics": {"age_years": 56, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 70, "unit": "kg"}, "height": {"value": 165, "unit": "cm"}},
            "conditions": [_cond("breast_cancer"), _cond("rheumatoid_arthritis"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT")],
            "medications": [],
            "clinical_notes": "56yo postmenopausal female with ER+ breast cancer on aromatase inhibitor and comorbid rheumatoid arthritis.",
        },
        [
            _pair("NCT00702858", "INELIGIBLE", ["conflicting_evidence"], "Diagnosis of rheumatoid arthritis explicitly excluded in Blue Citrus AIT study."),
            _pair("NCT07390448", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Female, Age 56, BMI 25.7, pregnancy/lactation absent; ASA/surgery unsupported."),
            _pair("NCT07446504", "INELIGIBLE", ["conflicting_evidence"], "RA study excludes history of cancer."),
            _pair("NCT06767618", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "RA present and age 56 in 18-75, but exercise/ASMA contraindications unsupported."),
        ],
    )

    add_case(
        "EXP-BC-08",
        "breast_cancer",
        ["NCT00382785", "NCT07390448"],
        {
            "demographics": {"age_years": 42, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 66, "unit": "kg"}, "height": {"value": 166, "unit": "cm"}},
            "conditions": [_cond("breast_cancer", "ABSENT"), _cond("asthma"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT")],
            "medications": [],
            "clinical_notes": "42yo female with asthma; explicitly no history or diagnosis of breast cancer.",
        },
        [
            _pair("NCT00382785", "INELIGIBLE", ["clinical_negation"], "Breast cancer explicitly ABSENT triggers 'not diagnosed with breast cancer' exclusion."),
            _pair("NCT07390448", "INELIGIBLE", ["clinical_negation"], "Breast cancer explicitly ABSENT fails inclusion."),
            _pair("NCT07702708", "INELIGIBLE", ["clinical_negation"], "Breast cancer explicitly ABSENT fails inclusion."),
            _pair("NCT06216535", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Asthma present, age 42 in 18-75; smoking/substance abuse/exacerbations undocumented or unsupported."),
        ],
    )

    add_case(
        "EXP-BC-09",
        "breast_cancer",
        ["NCT07390448", "NCT04752150"],
        {
            "demographics": {"age_years": 31, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 65, "unit": "kg"}, "height": {"value": 165, "unit": "cm"}},
            "conditions": [_cond("breast_cancer"), _cond("lactation")],
            "medications": [],
            "clinical_notes": "31yo breastfeeding female with breast cancer, BMI 23.9.",
        },
        [
            _pair("NCT07390448", "INELIGIBLE", ["conflicting_evidence"], "Pregnancy or lactation explicitly excluded."),
            _pair("NCT04752150", "INELIGIBLE", ["conflicting_evidence"], "Pregnancy or lactation explicitly excluded."),
            _pair("NCT05933876", "INELIGIBLE", ["conflicting_evidence"], "Pregnancy or lactation explicitly excluded."),
            _pair("NCT00382785", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Lactation not excluded; English/internet unsupported."),
        ],
    )

    # ==========================================================================
    # DOMAIN 5: COPD (9 vignettes)
    # Protocols:
    # - NCT01287325: Age 35-80, COPD, FEV1 >=30%, FEV1/FVC <70%, cough (unsup); Excl: airway infection <4w, COPD exac <4w, CHF/cirrhosis, lung cancer
    # - NCT01378520: Age >=50, COPD, smoker >=10pk-yr (unsup), FEV1 30-80%, FEV1/FVC <70%; Excl: concomitant disease/ketoconazole interaction (unsup)
    # - NCT01580423: Age >=50, COPD, former smoker >10pk-yr, chronic bronchitis, FEV1 30-80%, FEV1/FVC <=70%; Excl: current smoker, pregnancy, concomitant disease (unsup)
    # - NCT04481555: Age >=40, COPD, GOLD E / LAMA-LABA-ICS (unsup); Excl: Asthma, Male <40, systemic corticosteroids within 14 days, investigator judgment (unsup)
    # - NCT01057797: Age >=45, FEV1/FVC <70 and FEV1 <80%, stable/GOLD (unsup); Excl: asthma, active infection, cancer, CHF, CKD, cirrhosis, alcohol/drug abuse, insulin
    # ==========================================================================

    add_case(
        "EXP-COPD-01",
        "copd",
        ["NCT01287325", "NCT01378520", "NCT04481555"],
        {
            "demographics": {"age_years": 64, "sex": "MALE"},
            "labs": {"fev1_pct": {"value": 54, "unit": "%"}, "fev1_fvc": {"value": 62, "unit": "%"}},
            "conditions": [_cond("copd"), _cond("asthma", "ABSENT"), _cond("heart_failure", "ABSENT"), _cond("cirrhosis", "ABSENT"), _cond("nsclc", "ABSENT"), _cond("active_infection", "ABSENT"), _cond("smoking", "ABSENT"), _cond("pregnancy", "ABSENT")],
            "medications": [_med("systemic_corticosteroids", "PRESENT", days_since_last_dose=30), _med("insulin", "ABSENT")],
            "clinical_notes": "64yo former-smoker male with moderate COPD (FEV1 54%, FEV1/FVC 62%), last oral steroid 30 days ago, no asthma/CHF/cirrhosis/lung cancer.",
        },
        [
            _pair("NCT01287325", "INSUFFICIENT_EVIDENCE", ["compound_criteria", "unsupported_criteria"], "Age 64, COPD, FEV1 54% >=30, FEV1/FVC 62% <70, CHF/cirrhosis/infection absent; self-reported cough criterion unsupported."),
            _pair("NCT04481555", "INSUFFICIENT_EVIDENCE", ["compound_criteria", "unsupported_criteria"], "Age >=40, COPD, asthma absent, steroid washout 30d > 14d; GOLD E & LAMA/LABA/ICS unsupported."),
            _pair("NCT01580423", "INSUFFICIENT_EVIDENCE", ["compound_criteria", "unsupported_criteria"], "FEV1 54% in 30-80, FEV1/FVC 62% <=70, not current smoker; chronic bronchitis & aprepitant interaction unsupported."),
            _pair("NCT00252135", "INELIGIBLE", ["irrelevant_trial_candidate", "clinical_negation"], "Asthma trial; asthma explicitly ABSENT.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-COPD-02",
        "copd",
        ["NCT01287325", "NCT01378520", "NCT01580423"],
        {
            "demographics": {"age_years": 62, "sex": "MALE"},
            "labs": {"fev1_pct": {"value": 58, "unit": "%"}, "fev1_fvc": {"value": 70, "unit": "%"}},
            "conditions": [_cond("copd"), _cond("smoking", "ABSENT"), _cond("pregnancy", "ABSENT")],
            "medications": [],
            "clinical_notes": "62yo male with COPD, FEV1 58%, FEV1/FVC ratio exactly 70%.",
        },
        [
            _pair("NCT01287325", "INELIGIBLE", ["numerical_boundary"], "FEV1/FVC 70% fails strict < 70% inclusion."),
            _pair("NCT01378520", "INELIGIBLE", ["numerical_boundary"], "FEV1/FVC 70% fails strict < 70% inclusion."),
            _pair("NCT01057797", "INELIGIBLE", ["numerical_boundary"], "FEV1/FVC 70% fails strict < 70% inclusion."),
            _pair("NCT01580423", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "FEV1/FVC 70% PASSES inclusive <= 70%, but bronchitis/pack-years/drug interactions unsupported."),
        ],
    )

    add_case(
        "EXP-COPD-03",
        "copd",
        ["NCT01287325", "NCT01378520", "NCT01580423"],
        {
            "demographics": {"age_years": 67, "sex": "FEMALE"},
            "labs": {"fev1_pct": {"value": 29, "unit": "%"}, "fev1_fvc": {"value": 51, "unit": "%"}},
            "conditions": [_cond("copd"), _cond("asthma", "ABSENT"), _cond("pregnancy", "ABSENT")],
            "medications": [],
            "clinical_notes": "67yo female with very severe COPD, FEV1 29% predicted, FEV1/FVC 51%.",
        },
        [
            _pair("NCT01287325", "INELIGIBLE", ["numerical_boundary"], "FEV1 29% fails >= 30% predicted."),
            _pair("NCT01378520", "INELIGIBLE", ["numerical_boundary"], "FEV1 29% fails 30-80% predicted."),
            _pair("NCT01580423", "INELIGIBLE", ["numerical_boundary"], "FEV1 29% fails 30-80% predicted."),
            _pair("NCT04481555", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "FEV1 < 30% fits severe COPD inclusion; LAMA/LABA/ICS & steroid washout require verification."),
        ],
    )

    add_case(
        "EXP-COPD-04",
        "copd",
        ["NCT04481555", "NCT01057797"],
        {
            "demographics": {"age_years": 58, "sex": "MALE"},
            "labs": {"fev1_pct": {"value": 52, "unit": "%"}, "fev1_fvc": {"value": 60, "unit": "%"}},
            "conditions": [_cond("copd"), _cond("asthma")],
            "medications": [],
            "clinical_notes": "58yo male with asthma-COPD overlap syndrome (both COPD and asthma), FEV1 52%, FEV1/FVC 60%.",
        },
        [
            _pair("NCT04481555", "INELIGIBLE", ["conflicting_evidence"], "Known asthma explicitly excluded."),
            _pair("NCT01057797", "INELIGIBLE", ["conflicting_evidence"], "Asthma explicitly excluded."),
            _pair("NCT01287325", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Asthma not excluded in NCT01287325, but CHF/cirrhosis/infection undocumented & cough unsupported."),
            _pair("NCT06216535", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Asthma present, but smoking/substance abuse/exacerbations missing or unsupported."),
        ],
    )

    add_case(
        "EXP-COPD-05",
        "copd",
        ["NCT04481555", "NCT01057797"],
        {
            "demographics": {"age_years": 60, "sex": "FEMALE"},
            "labs": {"fev1_pct": {"value": 48, "unit": "%"}, "fev1_fvc": {"value": 58, "unit": "%"}},
            "conditions": [_cond("copd"), _cond("asthma", "ABSENT"), _cond("pregnancy", "ABSENT")],
            "medications": [_med("systemic_corticosteroids", "PRESENT", days_since_last_dose=5)],
            "clinical_notes": "60yo female with COPD, finished prednisone taper 5 days ago.",
        },
        [
            _pair("NCT04481555", "INELIGIBLE", ["conflicting_evidence", "numerical_boundary"], "Systemic corticosteroid treatment 5 days ago triggers within-14-days exclusion."),
            _pair("NCT01057797", "INELIGIBLE", ["conflicting_evidence"], "Oral corticosteroids excluded."),
            _pair("NCT01287325", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "CHF/cirrhosis/infection undocumented and cough unsupported."),
            _pair("NCT00252135", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "Asthma trial excluding systemic steroids within 2 weeks.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-COPD-06",
        "copd",
        ["NCT01287325", "NCT01057797"],
        {
            "demographics": {"age_years": 66, "sex": "MALE"},
            "labs": {"fev1_pct": {"value": 55, "unit": "%"}, "fev1_fvc": {"value": 64, "unit": "%"}},
            "conditions": [_cond("copd"), _cond("heart_failure"), _cond("asthma", "ABSENT")],
            "medications": [],
            "clinical_notes": "66yo male with COPD and comorbid congestive heart failure, FEV1 55%, FEV1/FVC 64%.",
        },
        [
            _pair("NCT01287325", "INELIGIBLE", ["conflicting_evidence"], "Congestive heart failure explicitly excluded."),
            _pair("NCT01057797", "INELIGIBLE", ["conflicting_evidence"], "Congestive heart failure explicitly excluded."),
            _pair("NCT05122793", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "Previously diagnosed HF excluded.", is_relevant_trial=False),
            _pair("NCT04481555", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "HF not excluded in NCT04481555, but GOLD E / ICS / steroid washout require review."),
        ],
    )

    add_case(
        "EXP-COPD-07",
        "copd",
        ["NCT01580423", "NCT01378520"],
        {
            "demographics": {"age_years": 57, "sex": "MALE"},
            "labs": {"fev1_pct": {"value": 60, "unit": "%"}, "fev1_fvc": {"value": 65, "unit": "%"}},
            "conditions": [_cond("copd"), _cond("smoking"), _cond("pregnancy", "ABSENT")],
            "medications": [],
            "clinical_notes": "57yo active current smoker male with COPD, FEV1 60%, FEV1/FVC 65%.",
        },
        [
            _pair("NCT01580423", "INELIGIBLE", ["conflicting_evidence"], "Current smoker explicitly excluded in Substance P trial."),
            _pair("NCT01378520", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Current/former smoker allowed, FEV1 60% & ratio 65% met, but 10 pack-years & drug interactions unsupported."),
            _pair("NCT00893425", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "Smokers excluded in CKD diabetic nephropathy study.", is_relevant_trial=False),
            _pair("NCT06216535", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "Current tobacco use excluded in asthma escitalopram study.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-COPD-08",
        "copd",
        ["NCT01378520", "NCT01580423", "NCT01057797"],
        {
            "demographics": {"age_years": 48, "sex": "FEMALE"},
            "labs": {"fev1_pct": {"value": 81, "unit": "%"}, "fev1_fvc": {"value": 68, "unit": "%"}},
            "conditions": [_cond("copd"), _cond("asthma", "ABSENT"), _cond("pregnancy", "ABSENT")],
            "medications": [],
            "clinical_notes": "48yo female with mild COPD, FEV1 81% predicted, FEV1/FVC 68%.",
        },
        [
            _pair("NCT01378520", "INELIGIBLE", ["numerical_boundary"], "Age 48 < 50 and FEV1 81% > 80%."),
            _pair("NCT01580423", "INELIGIBLE", ["numerical_boundary"], "Age 48 < 50 and FEV1 81% > 80%."),
            _pair("NCT01057797", "INELIGIBLE", ["numerical_boundary"], "FEV1 81% fails FEV1 < 80%."),
            _pair("NCT01287325", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "missing_information", "unsupported_criteria"], "Age 48 in 35-80, FEV1 >=30, ratio <70; exclusions missing & cough unsupported."),
        ],
    )

    add_case(
        "EXP-COPD-09",
        "copd",
        ["NCT01287325", "NCT01378520"],
        {
            "demographics": {"age_years": 63, "sex": "MALE"},
            "labs": {},
            "conditions": [_cond("copd")],
            "medications": [],
            "clinical_notes": "63yo male with COPD; spirometry (FEV1, FEV1/FVC) and cardiac history missing.",
        },
        [
            _pair("NCT01287325", "INSUFFICIENT_EVIDENCE", ["missing_information"], "FEV1 and FEV1/FVC spirometry missing."),
            _pair("NCT01378520", "INSUFFICIENT_EVIDENCE", ["missing_information"], "FEV1 and FEV1/FVC spirometry missing."),
            _pair("NCT01057797", "INSUFFICIENT_EVIDENCE", ["missing_information"], "FEV1 and FEV1/FVC spirometry missing."),
            _pair("NCT07390448", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female-only breast cancer trial.", is_relevant_trial=False),
        ],
    )

    # ==========================================================================
    # DOMAIN 6: ASTHMA (8 vignettes)
    # Protocols:
    # - NCT00252135: Age >=12, Asthma, aeroallergen skin test (unsup), consent; Excl: Xolair hypersensitivity, systemic steroids <2w, experimental drug <30d, CF
    # - NCT06216535: Age 18-75, Asthma, ICS + >=2 exacerbations (unsup); Excl: substance abuse, smoking, depression/bipolar, antidepressant
    # - NCT03340740: Age 6-20, allergic rhinitis + wheezing (unsup); Excl: antihistamine <72h, non-asthma pulmonary
    # - NCT00045955: Age 12-80, non-pregnant/non-breastfeeding, FEV1 >40% + bronchodilator reversibility (unsup); Excl: otherwise healthy
    # - NCT04278404: Age <21 (0-20), pediatric PK study; Excl: pregnancy, dialysis <24h, investigator opinion (unsup)
    # ==========================================================================

    add_case(
        "EXP-ASTH-01",
        "asthma",
        ["NCT00252135", "NCT06216535", "NCT00045955"],
        {
            "demographics": {"age_years": 34, "sex": "FEMALE"},
            "labs": {"fev1_pct": {"value": 68, "unit": "%"}},
            "conditions": [_cond("asthma"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT"), _cond("smoking", "ABSENT"), _cond("substance_abuse", "ABSENT")],
            "medications": [_med("systemic_corticosteroids", "PRESENT", days_since_last_dose=45)],
            "clinical_notes": "34yo non-smoking female with moderate persistent asthma, FEV1 68%, no oral steroids in past 45 days.",
        },
        [
            _pair("NCT00252135", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age >=12, asthma, steroid washout 45d > 14d met; aeroallergen skin test & cystic fibrosis unsupported."),
            _pair("NCT06216535", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age 34 in 18-75, asthma, no smoking/substance abuse; >=2 exacerbations & antidepressant rules unsupported."),
            _pair("NCT00045955", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 34, non-pregnant/lactating, FEV1 68% > 40%; reversibility & SABA days unsupported."),
            _pair("NCT03340740", "INELIGIBLE", ["numerical_boundary"], "Age 34 exceeds maximumAge 20 Years."),
            _pair("NCT04481555", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "COPD trial excluding known asthma.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-ASTH-02",
        "asthma",
        ["NCT00252135", "NCT06216535"],
        {
            "demographics": {"age_years": 41, "sex": "MALE"},
            "labs": {"fev1_pct": {"value": 62, "unit": "%"}},
            "conditions": [_cond("asthma"), _cond("smoking"), _cond("substance_abuse")],
            "medications": [_med("systemic_corticosteroids", "PRESENT", days_since_last_dose=6)],
            "clinical_notes": "41yo male smoker with asthma exacerbation treated with prednisone 6 days ago and substance use disorder.",
        },
        [
            _pair("NCT00252135", "INELIGIBLE", ["conflicting_evidence", "numerical_boundary"], "Systemic corticosteroids 6 days ago triggers within-2-weeks exclusion."),
            _pair("NCT06216535", "INELIGIBLE", ["conflicting_evidence"], "Current substance use disorder and tobacco smoking excluded."),
            _pair("NCT01057797", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "Asthma and substance abuse excluded.", is_relevant_trial=False),
            _pair("NCT04278404", "INELIGIBLE", ["numerical_boundary"], "Age 41 exceeds < 21 years."),
        ],
    )

    add_case(
        "EXP-ASTH-03",
        "asthma",
        ["NCT00045955", "NCT00252135"],
        {
            "demographics": {"age_years": 28, "sex": "FEMALE"},
            "labs": {"fev1_pct": {"value": 40, "unit": "%"}},
            "conditions": [_cond("asthma"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT")],
            "medications": [],
            "clinical_notes": "28yo non-pregnant female with severe asthma, FEV1 exactly 40% predicted.",
        },
        [
            _pair("NCT00045955", "INELIGIBLE", ["numerical_boundary"], "FEV1 40% fails strict FEV1 > 40% inclusion."),
            _pair("NCT00252135", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Age >=12 and asthma met; steroid washout & aeroallergen test missing/unsupported."),
            _pair("NCT06216535", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Smoking/substance abuse undocumented and exacerbations unsupported."),
            _pair("NCT01378520", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "COPD minAge 50.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-ASTH-04",
        "asthma",
        ["NCT00045955", "NCT04278404"],
        {
            "demographics": {"age_years": 16, "sex": "FEMALE"},
            "labs": {"fev1_pct": {"value": 72, "unit": "%"}},
            "conditions": [_cond("asthma"), _cond("pregnancy")],
            "medications": [],
            "clinical_notes": "16yo pregnant female with asthma, FEV1 72%.",
        },
        [
            _pair("NCT00045955", "INELIGIBLE", ["clinical_negation", "conflicting_evidence"], "Pregnancy fails non-pregnant female requirement."),
            _pair("NCT04278404", "INELIGIBLE", ["conflicting_evidence"], "Known pregnancy explicitly excluded."),
            _pair("NCT06216535", "INELIGIBLE", ["numerical_boundary"], "Age 16 fails minimumAge 18 Years."),
            _pair("NCT03340740", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 16 in 6-20; allergic rhinitis/wheezing/antihistamine unsupported."),
        ],
    )

    add_case(
        "EXP-ASTH-05",
        "asthma",
        ["NCT03340740", "NCT04278404", "NCT00252135"],
        {
            "demographics": {"age_years": 11, "sex": "MALE"},
            "labs": {"fev1_pct": {"value": 76, "unit": "%"}},
            "conditions": [_cond("asthma"), _cond("pregnancy", "ABSENT")],
            "medications": [],
            "clinical_notes": "11yo boy with persistent allergic asthma and wheezing, FEV1 76%.",
        },
        [
            _pair("NCT00252135", "INELIGIBLE", ["numerical_boundary"], "Age 11 fails minimumAge 12 Years."),
            _pair("NCT00045955", "INELIGIBLE", ["numerical_boundary"], "Age 11 fails minimumAge 12 Years."),
            _pair("NCT03340740", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 11 in 6-20; allergic rhinitis/wheezing unsupported."),
            _pair("NCT04278404", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 11 < 21 and pregnancy absent; study drug / investigator judgment unsupported."),
        ],
    )

    add_case(
        "EXP-ASTH-06",
        "asthma",
        ["NCT00252135", "NCT06216535"],
        {
            "demographics": {"age_years": 77, "sex": "FEMALE"},
            "labs": {"fev1_pct": {"value": 64, "unit": "%"}},
            "conditions": [_cond("asthma"), _cond("pregnancy", "ABSENT"), _cond("lactation", "ABSENT")],
            "medications": [],
            "clinical_notes": "77yo female with late-onset asthma, FEV1 64%.",
        },
        [
            _pair("NCT06216535", "INELIGIBLE", ["numerical_boundary"], "Age 77 exceeds maximumAge 75 Years."),
            _pair("NCT00045955", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 77 <= 80, FEV1 64% > 40%; bronchodilator reversibility unsupported."),
            _pair("NCT00252135", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Age >=12 and asthma met; steroid washout & skin test missing/unsupported."),
            _pair("NCT05122793", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "HF screening maxAge 69.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-ASTH-07",
        "asthma",
        ["NCT00252135", "NCT06216535"],
        {
            "demographics": {"age_years": 38, "sex": "MALE"},
            "conditions": [_cond("asthma", "ABSENT"), _cond("type_2_diabetes"), _cond("type_1_diabetes", "ABSENT")],
            "medications": [_med("metformin")],
            "clinical_notes": "38yo male with T2D on metformin; explicitly no asthma.",
        },
        [
            _pair("NCT00252135", "INELIGIBLE", ["clinical_negation"], "Asthma explicitly ABSENT fails asthma inclusion."),
            _pair("NCT06216535", "INELIGIBLE", ["clinical_negation"], "Asthma explicitly ABSENT fails asthma inclusion."),
            _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 38 in 20-74, T2D+metformin met, T1D absent.", is_relevant_trial=True),
            _pair("NCT04481555", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "COPD minAge 40.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-ASTH-08",
        "asthma",
        ["NCT00045955", "NCT06216535"],
        {
            "demographics": {"age_years": 44, "sex": "FEMALE"},
            "labs": {},
            "conditions": [_cond("asthma")],
            "medications": [],
            "clinical_notes": "44yo female with asthma; spirometry FEV1, pregnancy, and smoking status undocumented.",
        },
        [
            _pair("NCT00045955", "INSUFFICIENT_EVIDENCE", ["missing_information"], "FEV1 and pregnancy/lactation undocumented."),
            _pair("NCT06216535", "INSUFFICIENT_EVIDENCE", ["missing_information"], "Smoking and substance use undocumented."),
            _pair("NCT00252135", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Steroid washout and aeroallergen test undocumented/unsupported."),
            _pair("NCT01932008", "INELIGIBLE", ["irrelevant_trial_candidate"], "Male-only CABG CKD study.", is_relevant_trial=False),
        ],
    )

    # ==========================================================================
    # DOMAIN 7: RHEUMATOID ARTHRITIS (8 vignettes)
    # Protocols:
    # - NCT06767618: Age 18-75, RA + volunteer consent; Excl: serious cardiopulmonary/neuro, planned exercise <3m, ASMA contraindications (unsup)
    # - NCT01866150: Age >=18, RA + methotrexate/biologic; Excl: primary diagnosis other than RA (unsup), biologic w/o MTX, experimental agent (unsup)
    # - NCT07446504: Age 18-70, RA + ACR criteria (unsup), consent; Excl: neuro, psych, visual/hearing, trauma/surgery <6m, cancer, thyroid
    # - NCT03025308: Age >=18, RA + investigator judgment + Gilead parent study (unsup); Excl: autoimmune other than RA (unsup), severe allergy, investigator judgment (unsup)
    # - NCT00843778: Age >=18, RA on DMARD + C87076 parent study (unsup); Excl: concomitant diseases/prior biologicals
    # ==========================================================================

    add_case(
        "EXP-RA-01",
        "rheumatoid_arthritis",
        ["NCT06767618", "NCT01866150", "NCT07446504"],
        {
            "demographics": {"age_years": 49, "sex": "FEMALE"},
            "conditions": [_cond("rheumatoid_arthritis"), _cond("malignancy", "ABSENT"), _cond("severe_allergy", "ABSENT"), _cond("pregnancy", "ABSENT")],
            "medications": [_med("biologic_dmard", duration_days=180)],
            "clinical_notes": "49yo female with established rheumatoid arthritis on methotrexate/adalimumab, no history of cancer or severe allergy.",
        },
        [
            _pair("NCT06767618", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age 49 in 18-75 and RA present; exercise program & ASMA contraindications unsupported."),
            _pair("NCT01866150", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age >=18, RA, DMARD/biologic present; NICE guidelines & experimental agent rules unsupported."),
            _pair("NCT07446504", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age 49 in 18-70, RA present, cancer absent; ACR criteria, thyroid, psychiatric & surgery <6m unsupported."),
            _pair("NCT03025308", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Gilead parent study & investigator judgment unsupported."),
            _pair("NCT00702858", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "Breast cancer AIT trial excluding rheumatoid arthritis.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-RA-02",
        "rheumatoid_arthritis",
        ["NCT07446504", "NCT03025308"],
        {
            "demographics": {"age_years": 55, "sex": "FEMALE"},
            "conditions": [_cond("rheumatoid_arthritis"), _cond("malignancy"), _cond("severe_allergy")],
            "medications": [_med("biologic_dmard")],
            "clinical_notes": "55yo female with rheumatoid arthritis, history of invasive cancer, and known severe drug hypersensitivity.",
        },
        [
            _pair("NCT07446504", "INELIGIBLE", ["conflicting_evidence"], "History of cancer explicitly excluded."),
            _pair("NCT03025308", "INELIGIBLE", ["conflicting_evidence"], "Known hypersensitivity / severe allergy explicitly excluded."),
            _pair("NCT06767618", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age 55 in 18-75 and RA present; ASMA exercise contraindications unsupported."),
            _pair("NCT03285074", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "CKD trial excluding malignancy.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-RA-03",
        "rheumatoid_arthritis",
        ["NCT07446504", "NCT06767618"],
        {
            "demographics": {"age_years": 73, "sex": "MALE"},
            "conditions": [_cond("rheumatoid_arthritis"), _cond("malignancy", "ABSENT")],
            "medications": [_med("biologic_dmard")],
            "clinical_notes": "73yo male with rheumatoid arthritis on methotrexate, no cancer.",
        },
        [
            _pair("NCT07446504", "INELIGIBLE", ["numerical_boundary"], "Age 73 exceeds maximumAge 70 Years."),
            _pair("NCT06767618", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "Age 73 passes <=75 and RA present; exercise/ASMA rules unsupported."),
            _pair("NCT01866150", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Age >=18, RA, DMARD met; NICE & experimental agent unsupported."),
            _pair("NCT07390448", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female breast surgery maxAge 60.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-RA-04",
        "rheumatoid_arthritis",
        ["NCT06767618", "NCT07446504"],
        {
            "demographics": {"age_years": 76, "sex": "FEMALE"},
            "conditions": [_cond("rheumatoid_arthritis"), _cond("malignancy", "ABSENT")],
            "medications": [_med("biologic_dmard")],
            "clinical_notes": "76yo female with rheumatoid arthritis on biologic DMARD.",
        },
        [
            _pair("NCT06767618", "INELIGIBLE", ["numerical_boundary"], "Age 76 exceeds maximumAge 75 Years."),
            _pair("NCT07446504", "INELIGIBLE", ["numerical_boundary"], "Age 76 exceeds maximumAge 70 Years."),
            _pair("NCT01866150", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "No upper age limit; NICE & experimental agent unsupported."),
            _pair("NCT00363948", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "T2D trial maxAge 74.", is_relevant_trial=False),
        ],
    )

    add_case(
        "EXP-RA-05",
        "rheumatoid_arthritis",
        ["NCT06767618", "NCT01866150"],
        {
            "demographics": {"age_years": 17, "sex": "FEMALE"},
            "conditions": [_cond("rheumatoid_arthritis")],
            "medications": [_med("biologic_dmard")],
            "clinical_notes": "17yo female with juvenile/early-onset rheumatoid arthritis on methotrexate.",
        },
        [
            _pair("NCT06767618", "INELIGIBLE", ["numerical_boundary"], "Age 17 fails minimumAge 18 Years."),
            _pair("NCT01866150", "INELIGIBLE", ["numerical_boundary"], "Age 17 fails >= 18 years."),
            _pair("NCT07446504", "INELIGIBLE", ["numerical_boundary"], "Age 17 fails >= 18 years."),
            _pair("NCT03025308", "INELIGIBLE", ["numerical_boundary"], "Age 17 fails >= 18 years."),
        ],
    )

    add_case(
        "EXP-RA-06",
        "rheumatoid_arthritis",
        ["NCT06767618", "NCT01866150"],
        {
            "demographics": {"age_years": 45, "sex": "MALE"},
            "conditions": [_cond("rheumatoid_arthritis", "ABSENT"), _cond("lupus")],
            "medications": [],
            "clinical_notes": "45yo male with systemic lupus erythematosus; rheumatoid arthritis explicitly absent.",
        },
        [
            _pair("NCT06767618", "INELIGIBLE", ["clinical_negation"], "Rheumatoid arthritis explicitly ABSENT fails RA inclusion."),
            _pair("NCT01866150", "INELIGIBLE", ["clinical_negation"], "Rheumatoid arthritis explicitly ABSENT fails RA inclusion."),
            _pair("NCT00843778", "INELIGIBLE", ["clinical_negation"], "Rheumatoid arthritis explicitly ABSENT fails RA inclusion."),
            _pair("NCT03025308", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Autoimmune disease other than RA & investigator judgment require clinician review."),
        ],
    )

    add_case(
        "EXP-RA-07",
        "rheumatoid_arthritis",
        ["NCT01866150", "NCT00843778"],
        {
            "demographics": {"age_years": 51, "sex": "FEMALE"},
            "conditions": [_cond("rheumatoid_arthritis")],
            "medications": [_med("biologic_dmard", "ABSENT")],
            "clinical_notes": "51yo female with early rheumatoid arthritis, explicitly not on methotrexate or any biologic DMARD.",
        },
        [
            _pair("NCT01866150", "INELIGIBLE", ["clinical_negation"], "Biologic/methotrexate DMARD explicitly ABSENT fails DMARD inclusion."),
            _pair("NCT00843778", "INELIGIBLE", ["clinical_negation"], "DMARD therapy explicitly ABSENT."),
            _pair("NCT06767618", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "RA present and age 51 in 18-75; exercise/ASMA unsupported."),
            _pair("NCT07446504", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Cancer history undocumented and ACR criteria unsupported."),
        ],
    )

    add_case(
        "EXP-RA-08",
        "rheumatoid_arthritis",
        ["NCT06767618", "NCT07446504"],
        {
            "demographics": {"age_years": 40, "sex": "MALE"},
            "conditions": [_cond("rheumatoid_arthritis")],
            "medications": [],
            "clinical_notes": "40yo male with rheumatoid arthritis; medication history and comorbidities undocumented.",
        },
        [
            _pair("NCT06767618", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Cardiopulmonary/exercise exclusions undocumented/unsupported."),
            _pair("NCT07446504", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "Cancer history undocumented and ACR criteria unsupported."),
            _pair("NCT01866150", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "DMARD/biologic medication status undocumented."),
            _pair("NCT04752150", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female-only breast surgery study.", is_relevant_trial=False),
        ],
    )

    # ==========================================================================
    # DOMAIN 8: CHRONIC KIDNEY DISEASE (17 vignettes — extra depth for exact deterministic
    # POTENTIALLY_ELIGIBLE + boundary + negation + temporal + unsupported balance!)
    # Protocols:
    # - NCT00893425: Age >18 & <=65 (strict >18!), CKD + T2D + proteinuria; Excl: CAD, smokers, statins or ACEi/ARB
    # - NCT03285074: Age 18-90, CKD eGFR <60; Excl: cirrhosis, malignancy, acute CV event <3m, amputee (unsup), pregnancy, pacemaker (unsup), metallic implant (unsup)
    # - NCT01353417: Age >=18, creatinine <3.0 mg/dL, tacrolimus >2w, renal transplant >=6m (unsup), consent; Excl: acute rejection <3m (unsup)
    # - NCT03556540: Age 40-70, CKD + hemodialysis; Excl: BMI >30, cardiac surgery <6m, pacemaker, hospitalized (unsup)
    # - NCT01932008: MALE, Age 40-75, CKD + CABG (unsup); Excl: cancer, amputation, stroke/cerebrovascular, lung deficit
    # - NCT01562340: Age 18-85, CKD/ESRD hemodialysis + life expectancy >1y (unsup); Excl: malignancy, MI/stroke <3m, pregnancy
    # ==========================================================================

    # CKD-01: Clean POTENTIALLY_ELIGIBLE on BOTH NCT00893425 AND NCT00363948; fails NCT03285074 (eGFR 92 >= 60)
    add_case(
        "EXP-CKD-01",
        "ckd",
        ["NCT00893425", "NCT00363948"],
        {
            "demographics": {"age_years": 46, "sex": "MALE"},
            "labs": {"egfr": {"value": 92, "unit": "mL/min/1.73m2"}, "hba1c": {"value": 7.5, "unit": "%"}},
            "conditions": [_cond("chronic_kidney_disease"), _cond("type_2_diabetes"), _cond("proteinuria"), _cond("coronary_artery_disease", "ABSENT"), _cond("smoking", "ABSENT"), _cond("type_1_diabetes", "ABSENT")],
            "medications": [_med("metformin"), _med("statin", "ABSENT"), _med("ace_inhibitor_arb", "ABSENT")],
            "clinical_notes": "46yo non-smoker male with stage 1 CKD, Type 2 diabetes, and proteinuria on metformin; no CAD, statins, or ACEi/ARB.",
        },
        [
            _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["compound_criteria", "clinical_negation"], "Age 46 > 18 & <= 65, CKD+T2D+proteinuria present, CAD/smoking/statin/RAS blocker explicitly absent."),
            _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 46 in 20-74, T2D+metformin met, T1D absent."),
            _pair("NCT03285074", "INELIGIBLE", ["numerical_boundary"], "eGFR 92 fails eGFR < 60 inclusion."),
            _pair("NCT01932008", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "MALE, Age 46, CKD met; CABG surgery & exclusions unsupported."),
            _pair("NCT07390448", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female-only breast cancer trial.", is_relevant_trial=False),
        ],
    )

    # CKD-02: Exact strict age boundary Age=18 fails NCT00893425 ("Older than 18 years")!
    add_case(
        "EXP-CKD-02",
        "ckd",
        ["NCT00893425", "NCT03285074"],
        {
            "demographics": {"age_years": 18, "sex": "FEMALE"},
            "labs": {"egfr": {"value": 60, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("chronic_kidney_disease"), _cond("type_2_diabetes"), _cond("proteinuria"), _cond("coronary_artery_disease", "ABSENT"), _cond("smoking", "ABSENT")],
            "medications": [_med("statin", "ABSENT"), _med("ace_inhibitor_arb", "ABSENT")],
            "clinical_notes": "18yo female with diabetic proteinuria, CKD, eGFR exactly 60 mL/min/1.73m2.",
        },
        [
            _pair("NCT00893425", "INELIGIBLE", ["numerical_boundary"], "Age 18 fails strict 'Older than 18 years of age' inclusion."),
            _pair("NCT03285074", "INELIGIBLE", ["numerical_boundary"], "eGFR 60 fails strict eGFR < 60 inclusion."),
            _pair("NCT00363948", "INELIGIBLE", ["numerical_boundary"], "Age 18 below minimumAge 20 Years."),
            _pair("NCT03556540", "INELIGIBLE", ["numerical_boundary"], "Age 18 below minimumAge 40 Years."),
        ],
    )

    # CKD-03: Exact strict boundary Age=19 passes NCT00893425 & eGFR=59 passes NCT03285074 eGFR < 60!
    add_case(
        "EXP-CKD-03",
        "ckd",
        ["NCT00893425", "NCT03285074"],
        {
            "demographics": {"age_years": 19, "sex": "FEMALE"},
            "labs": {"egfr": {"value": 59, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("chronic_kidney_disease"), _cond("type_2_diabetes"), _cond("proteinuria"), _cond("coronary_artery_disease", "ABSENT"), _cond("smoking", "ABSENT"), _cond("cirrhosis", "ABSENT"), _cond("malignancy", "ABSENT"), _cond("pregnancy", "ABSENT")],
            "medications": [_med("statin", "ABSENT"), _med("ace_inhibitor_arb", "ABSENT")],
            "clinical_notes": "19yo female with T2D, proteinuria, CKD (eGFR 59), non-smoker, no CAD/cirrhosis/malignancy/pregnancy/statin/RAS.",
        },
        [
            _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["numerical_boundary", "compound_criteria"], "Exact strict boundary Age 19 > 18 passes; CKD+T2D+proteinuria present, all exclusions absent."),
            _pair("NCT03285074", "INSUFFICIENT_EVIDENCE", ["numerical_boundary", "unsupported_criteria"], "eGFR 59 < 60 met and cirrhosis/malignancy/pregnancy absent, but pacemaker/amputee/metallic implant unsupported."),
            _pair("NCT00363948", "INELIGIBLE", ["numerical_boundary"], "Age 19 fails minimumAge 20 Years."),
            _pair("NCT01287325", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "COPD minAge 35.", is_relevant_trial=False),
        ],
    )

    # CKD-04: Upper boundary Age=65 passes NCT00893425 (POTENTIALLY_ELIGIBLE); Age=66 fails in CKD-05
    add_case(
        "EXP-CKD-04",
        "ckd",
        ["NCT00893425", "NCT00363948"],
        {
            "demographics": {"age_years": 65, "sex": "FEMALE"},
            "labs": {"egfr": {"value": 84, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("chronic_kidney_disease"), _cond("type_2_diabetes"), _cond("proteinuria"), _cond("coronary_artery_disease", "ABSENT"), _cond("smoking", "ABSENT"), _cond("type_1_diabetes", "ABSENT")],
            "medications": [_med("metformin"), _med("statin", "ABSENT"), _med("ace_inhibitor_arb", "ABSENT")],
            "clinical_notes": "65yo female with stage 1 diabetic nephropathy, T2D, proteinuria on metformin; no CAD/smoking/statin/ACEi.",
        },
        [
            _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["numerical_boundary", "compound_criteria"], "Exact upper boundary Age 65 <= 65 passes all criteria."),
            _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 65 in 20-74, T2D+metformin met, T1D absent."),
            _pair("NCT03285074", "INELIGIBLE", ["numerical_boundary"], "eGFR 84 fails < 60."),
            _pair("NCT06528743", "INELIGIBLE", ["irrelevant_trial_candidate"], "NSCLC study.", is_relevant_trial=False),
        ],
    )

    # CKD-05: Upper boundary Age=66 fails NCT00893425; active ACEi/ARB also checked in CKD-06
    add_case(
        "EXP-CKD-05",
        "ckd",
        ["NCT00893425", "NCT00363948"],
        {
            "demographics": {"age_years": 66, "sex": "MALE"},
            "labs": {"egfr": {"value": 72, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("chronic_kidney_disease"), _cond("type_2_diabetes"), _cond("proteinuria"), _cond("coronary_artery_disease", "ABSENT"), _cond("smoking", "ABSENT"), _cond("type_1_diabetes", "ABSENT")],
            "medications": [_med("metformin"), _med("statin", "ABSENT"), _med("ace_inhibitor_arb", "ABSENT")],
            "clinical_notes": "66yo male with T2D, CKD, proteinuria on metformin; no CAD/smoking/statin/RAS.",
        },
        [
            _pair("NCT00893425", "INELIGIBLE", ["numerical_boundary"], "Age 66 exceeds maximumAge 65 Years."),
            _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 66 in 20-74, T2D+metformin met, T1D absent."),
            _pair("NCT03285074", "INELIGIBLE", ["numerical_boundary"], "eGFR 72 fails < 60."),
            _pair("NCT01057797", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "COPD trial excludes kidney disease.", is_relevant_trial=False),
        ],
    )

    # CKD-06: Conflicting RAS blocker (lisinopril) excludes NCT00893425 despite meeting all inclusions
    add_case(
        "EXP-CKD-06",
        "ckd",
        ["NCT00893425", "NCT00363948"],
        {
            "demographics": {"age_years": 51, "sex": "FEMALE"},
            "labs": {"egfr": {"value": 81, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("chronic_kidney_disease"), _cond("type_2_diabetes"), _cond("proteinuria"), _cond("coronary_artery_disease", "ABSENT"), _cond("smoking", "ABSENT"), _cond("type_1_diabetes", "ABSENT")],
            "medications": [_med("metformin"), _med("statin", "ABSENT"), _med("ace_inhibitor_arb")],
            "clinical_notes": "51yo female with T2D, CKD, proteinuria on metformin and lisinopril (ACE inhibitor).",
        },
        [
            _pair("NCT00893425", "INELIGIBLE", ["conflicting_evidence"], "Taking renin-angiotensin blocker (ACEi/ARB) explicitly excluded."),
            _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 51 in 20-74, T2D+metformin met, T1D absent."),
            _pair("NCT03285074", "INELIGIBLE", ["numerical_boundary"], "eGFR 81 fails < 60."),
            _pair("NCT01235182", "INELIGIBLE", ["irrelevant_trial_candidate", "conflicting_evidence"], "Dyspnea study excludes renal insufficiency.", is_relevant_trial=False),
        ],
    )

    # CKD-07: Conflicting CAD excludes NCT00893425; acute MI 20 days ago excludes NCT01562340 & NCT03285074
    add_case(
        "EXP-CKD-07",
        "ckd",
        ["NCT00893425", "NCT01562340", "NCT03285074"],
        {
            "demographics": {"age_years": 59, "sex": "MALE"},
            "labs": {"egfr": {"value": 18, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("chronic_kidney_disease"), _cond("hemodialysis"), _cond("type_2_diabetes"), _cond("proteinuria"), _cond("coronary_artery_disease"), _cond("myocardial_infarction", days_since_event=20), _cond("smoking", "ABSENT")],
            "medications": [_med("statin", "ABSENT"), _med("ace_inhibitor_arb", "ABSENT")],
            "clinical_notes": "59yo male with ESRD on hemodialysis, eGFR 18, T2D, proteinuria, CAD, and acute MI 20 days ago.",
        },
        [
            _pair("NCT00893425", "INELIGIBLE", ["conflicting_evidence"], "Coronary artery disease explicitly excluded."),
            _pair("NCT01562340", "INELIGIBLE", ["conflicting_evidence", "numerical_boundary"], "Myocardial infarction 20 days ago triggers within-3-months atherosclerotic exclusion."),
            _pair("NCT03556540", "INSUFFICIENT_EVIDENCE", ["missing_information", "unsupported_criteria"], "BMI missing and hospitalization/MMSE/pacemaker unsupported."),
            _pair("NCT02957838", "INELIGIBLE", ["conflicting_evidence"], "Renal failure / CKD excluded in C18:0 T2D study."),
        ],
    )

    # CKD-08: Serum creatinine SI conversion (265.2 umol/L = 3.0 mg/dL -> fails strict < 3.0 mg/dL in NCT01353417!)
    add_case(
        "EXP-CKD-08",
        "ckd",
        ["NCT01353417", "NCT03285074"],
        {
            "demographics": {"age_years": 54, "sex": "MALE"},
            "labs": {"creatinine": {"value": 266.0, "unit": "umol/L"}, "egfr": {"value": 34, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("chronic_kidney_disease"), _cond("cirrhosis", "ABSENT"), _cond("malignancy", "ABSENT"), _cond("pregnancy", "ABSENT")],
            "medications": [_med("immunosuppressant", duration_days=120)],
            "clinical_notes": "54yo male post-renal transplant on tacrolimus with serum creatinine 266 umol/L (~3.01 mg/dL), eGFR 34.",
        },
        [
            _pair("NCT01353417", "INELIGIBLE", ["numerical_boundary"], "Creatinine 266 umol/L = 3.01 mg/dL fails strict < 3.0 mg/dL inclusion."),
            _pair("NCT03285074", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "eGFR 34 < 60 met; amputee/pacemaker/metallic implant unsupported."),
            _pair("NCT01932008", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "Male, Age 54, CKD; CABG unsupported."),
            _pair("NCT00382785", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female-only breast cancer study.", is_relevant_trial=False),
        ],
    )

    # CKD-09: Hemodialysis patient with BMI 31.2 > 30 fails NCT03556540; cancer fails NCT01932008 & NCT01562340
    add_case(
        "EXP-CKD-09",
        "ckd",
        ["NCT03556540", "NCT01932008", "NCT01562340"],
        {
            "demographics": {"age_years": 61, "sex": "MALE"},
            "vitals": {"weight": {"value": 96, "unit": "kg"}, "height": {"value": 175, "unit": "cm"}},
            "labs": {"egfr": {"value": 12, "unit": "mL/min/1.73m2"}},
            "conditions": [_cond("chronic_kidney_disease"), _cond("hemodialysis"), _cond("malignancy")],
            "medications": [],
            "clinical_notes": "61yo male with ESRD on hemodialysis, BMI 31.35 kg/m2, and active malignancy.",
        },
        [
            _pair("NCT03556540", "INELIGIBLE", ["numerical_boundary"], "BMI 31.35 > 30 kg/m2 triggers exclusion."),
            _pair("NCT01932008", "INELIGIBLE", ["conflicting_evidence"], "Cancer explicitly excluded."),
            _pair("NCT01562340", "INELIGIBLE", ["conflicting_evidence"], "Active malignancy explicitly excluded."),
            _pair("NCT03285074", "INELIGIBLE", ["conflicting_evidence"], "Malignancy explicitly excluded."),
        ],
    )

    # CKD-10: Missing CAD/smoking/statin/RAS status on NCT00893425 -> INSUFFICIENT_EVIDENCE!
    add_case(
        "EXP-CKD-10",
        "ckd",
        ["NCT00893425", "NCT03285074"],
        {
            "demographics": {"age_years": 50, "sex": "FEMALE"},
            "labs": {},
            "conditions": [_cond("chronic_kidney_disease"), _cond("type_2_diabetes"), _cond("proteinuria")],
            "medications": [],
            "clinical_notes": "50yo female with T2D, CKD, proteinuria; eGFR, CAD, smoking, and medication list not documented.",
        },
        [
            _pair("NCT00893425", "INSUFFICIENT_EVIDENCE", ["missing_information"], "CAD, smoking, statin, and RAS blocker exclusions undocumented."),
            _pair("NCT03285074", "INSUFFICIENT_EVIDENCE", ["missing_information"], "eGFR missing and exclusions undocumented."),
            _pair("NCT00363948", "INSUFFICIENT_EVIDENCE", ["missing_information"], "Metformin and T1D undocumented."),
            _pair("NCT01932008", "INELIGIBLE", ["irrelevant_trial_candidate"], "Male-only CABG CKD trial.", is_relevant_trial=False),
        ],
    )

    # Additional 11 diverse high-signal vignettes across T2D & CKD & cross-domain combinations
    # to reach >= 72 vignettes and >= 320 pairs with strong class balance across all 3 outcomes!
    extra_specs = [
        # (id, domain, age, sex, weight_kg, height_cm, hba1c, egfr, present_conds, absent_conds, present_meds, absent_meds, notes, rel_ncts, pair_defs)
        (
            "EXP-MIX-01", "diabetes", 28, "MALE", 84, 178, 7.3, 95,
            ["type_2_diabetes"], ["type_1_diabetes"], ["metformin"], ["insulin"],
            "28yo male with T2D on metformin monotherapy, HbA1c 7.3%, T1D absent.",
            ["NCT00363948"],
            [
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 28 in 20-74, T2D+metformin met, T1D absent."),
                _pair("NCT00629213", "INELIGIBLE", ["numerical_boundary", "conflicting_evidence"], "Age 28 < 40 and T2D excluded."),
                _pair("NCT03285074", "INELIGIBLE", ["numerical_boundary"], "eGFR 95 >= 60.", is_relevant_trial=False),
                _pair("NCT01051674", "INELIGIBLE", ["numerical_boundary"], "BMI 26.5 < 30.0."),
            ],
        ),
        (
            "EXP-MIX-02", "diabetes", 37, "FEMALE", 72, 165, 8.2, 88,
            ["type_2_diabetes"], ["type_1_diabetes", "pregnancy"], ["metformin"], ["insulin"],
            "37yo female with T2D on metformin, HbA1c 8.2%, T1D absent.",
            ["NCT00363948"],
            [
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 37 in 20-74, T2D+metformin met, T1D absent."),
                _pair("NCT01051674", "INELIGIBLE", ["numerical_boundary"], "BMI 26.4 < 30.0."),
                _pair("NCT01378520", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "COPD minAge 50.", is_relevant_trial=False),
                _pair("NCT05122793", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "HerzCheck minAge 40.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-03", "diabetes", 60, "MALE", 88, 176, 7.7, 91,
            ["type_2_diabetes", "chronic_kidney_disease", "proteinuria"], ["type_1_diabetes", "coronary_artery_disease", "smoking"], ["metformin"], ["statin", "ace_inhibitor_arb"],
            "60yo non-smoker male with T2D, stage 1 CKD, proteinuria on metformin; no CAD/statin/RAS.",
            ["NCT00363948", "NCT00893425"],
            [
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets T2D+metformin, T1D absent."),
                _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["compound_criteria", "clinical_negation"], "Meets CKD+T2D+proteinuria, Age 60 <=65, exclusions absent."),
                _pair("NCT03285074", "INELIGIBLE", ["numerical_boundary"], "eGFR 91 >= 60."),
                _pair("NCT07390448", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female breast surgery study.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-04", "ckd", 31, "FEMALE", 63, 164, 7.1, 98,
            ["type_2_diabetes", "chronic_kidney_disease", "proteinuria"], ["type_1_diabetes", "coronary_artery_disease", "smoking"], ["metformin"], ["statin", "ace_inhibitor_arb"],
            "31yo non-smoker female with early diabetic nephropathy, T2D, proteinuria on metformin; no CAD/statin/RAS.",
            ["NCT00893425", "NCT00363948"],
            [
                _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 31 in (18,65], CKD+T2D+proteinuria present, all exclusions absent."),
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 31 in 20-74, T2D+metformin met, T1D absent."),
                _pair("NCT03285074", "INELIGIBLE", ["numerical_boundary"], "eGFR 98 >= 60."),
                _pair("NCT04481555", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "COPD minAge 40.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-05", "ckd", 42, "MALE", 82, 174, 8.0, 86,
            ["type_2_diabetes", "chronic_kidney_disease", "proteinuria"], ["type_1_diabetes", "coronary_artery_disease", "smoking"], ["metformin"], ["statin", "ace_inhibitor_arb"],
            "42yo non-smoker male with T2D, CKD stage 1, proteinuria on metformin; no CAD/statin/ACEi.",
            ["NCT00893425", "NCT00363948"],
            [
                _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00893425 criteria."),
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00363948 criteria."),
                _pair("NCT00629213", "INELIGIBLE", ["conflicting_evidence"], "T2D excluded."),
                _pair("NCT04752150", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female breast surgery study.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-06", "diabetes", 69, "FEMALE", 74, 160, 7.6, 82,
            ["type_2_diabetes"], ["type_1_diabetes"], ["metformin"], ["insulin"],
            "69yo female with T2D on metformin monotherapy, T1D absent.",
            ["NCT00363948"],
            [
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 69 in 20-74, T2D+metformin met, T1D absent."),
                _pair("NCT00893425", "INELIGIBLE", ["numerical_boundary"], "Age 69 > 65."),
                _pair("NCT01051674", "INELIGIBLE", ["numerical_boundary"], "BMI 28.9 < 30.0."),
                _pair("NCT03340740", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "Pediatric asthma maxAge 20.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-07", "ckd", 24, "MALE", 76, 178, 7.9, 96,
            ["type_2_diabetes", "chronic_kidney_disease", "proteinuria"], ["type_1_diabetes", "coronary_artery_disease", "smoking"], ["metformin"], ["statin", "ace_inhibitor_arb"],
            "24yo non-smoker male with young-onset T2D, proteinuria, stage 1 CKD on metformin; no CAD/statin/RAS.",
            ["NCT00893425", "NCT00363948"],
            [
                _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 24 in (18,65], CKD+T2D+proteinuria, exclusions absent."),
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 24 in 20-74, T2D+metformin, T1D absent."),
                _pair("NCT04639414", "INELIGIBLE", ["numerical_boundary"], "Age 24 < 25."),
                _pair("NCT01580423", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "COPD minAge 50.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-08", "diabetes", 54, "MALE", 86, 179, 8.8, 77,
            ["type_2_diabetes"], ["type_1_diabetes", "heart_failure", "copd", "stroke"], ["metformin"], ["insulin"],
            "54yo male with T2D on metformin, HbA1c 8.8%, no T1D/HF/COPD/stroke.",
            ["NCT00363948", "NCT03615755"],
            [
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 54 in 20-74, T2D+metformin met, T1D absent."),
                _pair("NCT03615755", "INSUFFICIENT_EVIDENCE", ["unsupported_criteria"], "T2D & age >18 met and HF/COPD/stroke absent; DFU Wagner 3-4 unsupported."),
                _pair("NCT01051674", "INELIGIBLE", ["numerical_boundary"], "BMI 26.8 < 30.0."),
                _pair("NCT07702708", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female breast cancer study.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-09", "ckd", 36, "FEMALE", 65, 162, 7.4, 90,
            ["type_2_diabetes", "chronic_kidney_disease", "proteinuria"], ["type_1_diabetes", "coronary_artery_disease", "smoking"], ["metformin"], ["statin", "ace_inhibitor_arb"],
            "36yo non-smoker female with T2D, proteinuria, stage 1 CKD on metformin; no CAD/statin/RAS.",
            ["NCT00893425", "NCT00363948"],
            [
                _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00893425 criteria."),
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00363948 criteria."),
                _pair("NCT03285074", "INELIGIBLE", ["numerical_boundary"], "eGFR 90 >= 60."),
                _pair("NCT01932008", "INELIGIBLE", ["irrelevant_trial_candidate"], "Male-only CABG CKD study.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-10", "diabetes", 47, "MALE", 79, 175, 9.1, 85,
            ["type_2_diabetes"], ["type_1_diabetes"], ["metformin"], ["insulin"],
            "47yo male with T2D on metformin monotherapy, HbA1c 9.1%, T1D absent.",
            ["NCT00363948"],
            [
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 47 in 20-74, T2D+metformin, T1D absent."),
                _pair("NCT01051674", "INELIGIBLE", ["numerical_boundary"], "BMI 25.8 < 30.0."),
                _pair("NCT00629213", "INELIGIBLE", ["conflicting_evidence"], "T2D excluded."),
                _pair("NCT00382785", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female breast cancer study.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-11", "ckd", 62, "FEMALE", 68, 164, 7.8, 83,
            ["type_2_diabetes", "chronic_kidney_disease", "proteinuria"], ["type_1_diabetes", "coronary_artery_disease", "smoking"], ["metformin"], ["statin", "ace_inhibitor_arb"],
            "62yo non-smoker female with diabetic proteinuria, stage 1 CKD, T2D on metformin; no CAD/statin/RAS.",
            ["NCT00893425", "NCT00363948"],
            [
                _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 62 <=65, CKD+T2D+proteinuria, exclusions absent."),
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 62 in 20-74, T2D+metformin, T1D absent."),
                _pair("NCT07390448", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "Breast surgery maxAge 60.", is_relevant_trial=False),
                _pair("NCT03285074", "INELIGIBLE", ["numerical_boundary"], "eGFR 83 >= 60."),
            ],
        ),
        (
            "EXP-MIX-12", "diabetes", 50, "FEMALE", 70, 166, 7.2, 92,
            ["type_2_diabetes", "chronic_kidney_disease", "proteinuria"], ["type_1_diabetes", "coronary_artery_disease", "smoking"], ["metformin"], ["statin", "ace_inhibitor_arb"],
            "50yo non-smoker female with T2D, proteinuria, early CKD on metformin; no CAD/statin/RAS.",
            ["NCT00363948", "NCT00893425"],
            [
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00363948 criteria."),
                _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00893425 criteria."),
                _pair("NCT01051674", "INELIGIBLE", ["numerical_boundary"], "BMI 25.4 < 30.0."),
                _pair("NCT04278404", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "Pediatric PK maxAge 20.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-13", "diabetes", 41, "MALE", 83, 177, 8.5, 89,
            ["type_2_diabetes", "chronic_kidney_disease", "proteinuria"], ["type_1_diabetes", "coronary_artery_disease", "smoking"], ["metformin"], ["statin", "ace_inhibitor_arb"],
            "41yo non-smoker male with T2D, CKD stage 1, proteinuria on metformin; no CAD/statin/RAS.",
            ["NCT00363948", "NCT00893425"],
            [
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00363948 criteria."),
                _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00893425 criteria."),
                _pair("NCT03285074", "INELIGIBLE", ["numerical_boundary"], "eGFR 89 >= 60."),
                _pair("NCT01279018", "INELIGIBLE", ["irrelevant_trial_candidate"], "Female-only breast cancer study.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-14", "ckd", 57, "FEMALE", 69, 165, 8.3, 87,
            ["type_2_diabetes", "chronic_kidney_disease", "proteinuria"], ["type_1_diabetes", "coronary_artery_disease", "smoking"], ["metformin"], ["statin", "ace_inhibitor_arb"],
            "57yo non-smoker female with T2D, stage 1 CKD, proteinuria on metformin; no CAD/statin/RAS.",
            ["NCT00893425", "NCT00363948"],
            [
                _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00893425 criteria."),
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00363948 criteria."),
                _pair("NCT00629213", "INELIGIBLE", ["conflicting_evidence"], "T2D excluded."),
                _pair("NCT01051674", "INELIGIBLE", ["numerical_boundary"], "BMI 25.3 < 30.0."),
            ],
        ),
        (
            "EXP-MIX-15", "diabetes", 71, "MALE", 81, 174, 7.6, 80,
            ["type_2_diabetes"], ["type_1_diabetes"], ["metformin"], ["insulin"],
            "71yo male with T2D on metformin monotherapy, T1D absent.",
            ["NCT00363948"],
            [
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Age 71 in 20-74, T2D+metformin, T1D absent."),
                _pair("NCT00893425", "INELIGIBLE", ["numerical_boundary"], "Age 71 > 65."),
                _pair("NCT01051674", "INELIGIBLE", ["numerical_boundary"], "BMI 26.8 < 30.0."),
                _pair("NCT05122793", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "HerzCheck maxAge 69.", is_relevant_trial=False),
            ],
        ),
        (
            "EXP-MIX-16", "diabetes", 22, "FEMALE", 66, 167, 8.0, 99,
            ["type_2_diabetes", "chronic_kidney_disease", "proteinuria"], ["type_1_diabetes", "coronary_artery_disease", "smoking"], ["metformin"], ["statin", "ace_inhibitor_arb"],
            "22yo non-smoker female with early T2D, proteinuria, stage 1 CKD on metformin; no CAD/statin/RAS.",
            ["NCT00363948", "NCT00893425"],
            [
                _pair("NCT00363948", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00363948 criteria."),
                _pair("NCT00893425", "POTENTIALLY_ELIGIBLE", ["compound_criteria"], "Meets all NCT00893425 criteria."),
                _pair("NCT04639414", "INELIGIBLE", ["numerical_boundary"], "Age 22 < 25."),
                _pair("NCT01378520", "INELIGIBLE", ["irrelevant_trial_candidate", "numerical_boundary"], "COPD minAge 50.", is_relevant_trial=False),
            ],
        ),
    ]

    for (
        cid, dom, age, sex, wt, ht, a1c, egfr, p_conds, a_conds, p_meds, a_meds, notes, rels, pdefs
    ) in extra_specs:
        add_case(
            cid,
            dom,
            rels,
            {
                "demographics": {"age_years": age, "sex": sex},
                "vitals": {"weight": {"value": wt, "unit": "kg"}, "height": {"value": ht, "unit": "cm"}},
                "labs": {"hba1c": {"value": a1c, "unit": "%"}, "egfr": {"value": egfr, "unit": "mL/min/1.73m2"}},
                "conditions": [_cond(c, "PRESENT") for c in p_conds] + [_cond(c, "ABSENT") for c in a_conds],
                "medications": [_med(m, "PRESENT") for m in p_meds] + [_med(m, "ABSENT") for m in a_meds],
                "clinical_notes": notes,
            },
            pdefs,
        )

    return cases


def main() -> None:
    available_ncts = _load_available_ncts()
    cases = _build_vignettes()

    missing_ncts: set[str] = set()
    outcome_counts: Counter[str] = Counter()
    domain_counts: Counter[str] = Counter()
    tag_counts: Counter[str] = Counter()
    unique_ncts: set[str] = set()
    total_pairs = 0

    for c in cases:
        domain_counts[c["domain"]] += 1
        for n in c["relevant_nct_ids"]:
            if n not in available_ncts:
                missing_ncts.add(n)
        for p in c["pairs"]:
            total_pairs += 1
            nct = p["nct_id"]
            unique_ncts.add(nct)
            if nct not in available_ncts:
                missing_ncts.add(nct)
            outcome_counts[p["expected_outcome"]] += 1
            for tg in p["challenge_tags"]:
                tag_counts[tg] += 1

    if missing_ncts:
        raise ValueError(f"Ground truth references NCT IDs absent from protocols_raw.json: {sorted(missing_ncts)}")
    if total_pairs < 300:
        raise ValueError(f"Expected >= 300 adjudicated pairs, got {total_pairs}")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8") as f:
        for c in cases:
            f.write(json.dumps(c) + "\n")

    print(
        json.dumps(
            {
                "output_path": str(OUT_PATH),
                "vignettes": len(cases),
                "total_pairs": total_pairs,
                "unique_protocols": len(unique_ncts),
                "domains": dict(domain_counts),
                "outcomes": dict(outcome_counts),
                "challenge_tags": dict(tag_counts),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
