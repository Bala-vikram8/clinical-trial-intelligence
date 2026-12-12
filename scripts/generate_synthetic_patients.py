"""Documented deterministic synthetic patient generator (Synthea-aligned schema).

Generates 1,200 synthetic clinical patient profiles split cleanly into:
- Development split: 700 profiles (seed=202601)
- Untouched Test split: 500 profiles (seed=202699)

Includes realistic clinical comorbidity correlations, unit heterogeneity (lb/kg, in/cm,
mmol/L vs mg/dL, /uL vs x10^9/L), explicit documented absences vs undocumented clinical
history/missing laboratory values, and temporal onset/washout metadata.
Zero real patient identifiers or PHI are ever used.
"""
from __future__ import annotations

import json
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.patient_normalizer import normalize_patient_profile  # noqa: E402

COHORTS_CONFIG = [
    ("type_2_diabetes", 0.25),
    ("heart_failure", 0.16),
    ("nsclc", 0.15),
    ("breast_cancer", 0.12),
    ("copd", 0.12),
    ("asthma", 0.08),
    ("rheumatoid_arthritis", 0.06),
    ("chronic_kidney_disease", 0.06),
]

EXCLUSION_POOL = [
    "type_1_diabetes",
    "diabetic_ketoacidosis",
    "myocardial_infarction",
    "stroke",
    "pregnancy",
    "lactation",
    "hepatitis_b",
    "hepatitis_c",
    "hiv",
    "cirrhosis",
    "active_infection",
    "brain_metastases",
    "pancreatitis",
    "malignancy",
    "severe_allergy",
]


def _iso_days_ago(ref: datetime, days_ago: int) -> str:
    return (ref - timedelta(days=days_ago)).isoformat()


def generate_patient(rng: random.Random, index: int, split_name: str, ref_dt: datetime) -> dict[str, Any]:
    prefix = "DEV" if split_name == "dev" else "TEST"
    patient_code = f"SYN-{prefix}-{index:04d}"

    # Sample primary clinical archetype
    r = rng.random()
    cum = 0.0
    primary = "type_2_diabetes"
    for cond_name, prob in COHORTS_CONFIG:
        cum += prob
        if r <= cum:
            primary = cond_name
            break

    if primary == "breast_cancer":
        sex = "FEMALE" if rng.random() < 0.98 else "MALE"
    else:
        sex = rng.choice(["MALE", "FEMALE"])

    if primary in {"copd", "heart_failure", "nsclc"}:
        age_years = round(rng.uniform(48.0, 82.0), 1)
    elif primary == "asthma":
        age_years = round(rng.uniform(19.0, 68.0), 1)
    else:
        age_years = round(rng.uniform(24.0, 79.0), 1)

    # Anthropometrics with intentional imperial vs metric heterogeneity
    height_cm = round(rng.gauss(170.0 if sex == "MALE" else 162.0, 8.0), 1)
    height_cm = max(145.0, min(198.0, height_cm))
    target_bmi = rng.uniform(23.5, 36.5) if primary == "type_2_diabetes" else rng.uniform(19.0, 33.0)
    weight_kg = round(target_bmi * ((height_cm / 100.0) ** 2), 1)

    use_imperial = rng.random() < 0.35
    vitals: dict[str, Any] = {
        "weight": (
            {"value": round(weight_kg * 2.20462, 1), "unit": "lb"}
            if use_imperial
            else {"value": weight_kg, "unit": "kg"}
        ),
        "height": (
            {"value": round(height_cm / 2.54, 1), "unit": "in"}
            if use_imperial
            else {"value": height_cm, "unit": "cm"}
        ),
        "sbp": {"value": round(rng.uniform(108.0, 158.0), 0), "unit": "mmHg", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 20))},
        "dbp": {"value": round(rng.uniform(66.0, 96.0), 0), "unit": "mmHg", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 20))},
    }

    if primary == "heart_failure" or rng.random() < 0.4:
        lvef_val = round(rng.uniform(24.0, 44.0) if primary == "heart_failure" else rng.uniform(52.0, 66.0), 1)
        vitals["lvef"] = {"value": lvef_val, "unit": "%", "measured_at": _iso_days_ago(ref_dt, rng.randint(5, 60))}

    if primary in {"nsclc", "breast_cancer"}:
        vitals["ecog"] = {"value": rng.choices([0, 1, 2], weights=[0.4, 0.45, 0.15])[0], "unit": "score"}

    if primary in {"copd", "asthma"}:
        vitals["fev1_pct"] = {"value": round(rng.uniform(38.0, 78.0), 1), "unit": "%", "measured_at": _iso_days_ago(ref_dt, rng.randint(3, 30))}

    # Labs with realistic unit variation and controlled missingness (~20% missing eGFR or HbA1c)
    labs: dict[str, Any] = {}
    if rng.random() > 0.15:
        hba1c_pct = round(rng.uniform(6.6, 10.8) if primary == "type_2_diabetes" else rng.uniform(5.1, 6.3), 1)
        if rng.random() < 0.15:
            # IFCC mmol/mol representation
            labs["hba1c"] = {
                "value": round((hba1c_pct - 2.15) * 10.929, 1),
                "unit": "mmol/mol",
                "measured_at": _iso_days_ago(ref_dt, rng.randint(2, 75)),
            }
        else:
            labs["hba1c"] = {
                "value": hba1c_pct,
                "unit": "%",
                "measured_at": _iso_days_ago(ref_dt, rng.randint(2, 75)),
            }

    if rng.random() > 0.18:
        egfr_val = round(rng.uniform(22.0, 56.0) if primary == "chronic_kidney_disease" else rng.uniform(42.0, 98.0), 1)
        labs["egfr"] = {
            "value": egfr_val,
            "unit": "mL/min/1.73m2",
            "measured_at": _iso_days_ago(ref_dt, rng.randint(2, 45)),
        }

    if rng.random() > 0.25:
        fpg_mg = round(rng.uniform(125.0, 240.0) if primary == "type_2_diabetes" else rng.uniform(82.0, 112.0), 1)
        if rng.random() < 0.25:
            labs["fpg"] = {"value": round(fpg_mg / 18.0182, 2), "unit": "mmol/L", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 30))}
        else:
            labs["fpg"] = {"value": fpg_mg, "unit": "mg/dL", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 30))}

    if rng.random() > 0.25:
        hb_gdl = round(rng.uniform(9.5, 15.2), 1)
        labs["hemoglobin"] = (
            {"value": round(hb_gdl * 10.0, 0), "unit": "g/L", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 25))}
            if rng.random() < 0.2
            else {"value": hb_gdl, "unit": "g/dL", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 25))}
        )

    if rng.random() > 0.3:
        plt_val = round(rng.uniform(110.0, 340.0), 1)
        labs["platelets"] = (
            {"value": round(plt_val * 1000.0, 0), "unit": "/uL", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 20))}
            if rng.random() < 0.25
            else {"value": plt_val, "unit": "x10^9/L", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 20))}
        )
        labs["anc"] = {"value": round(rng.uniform(1.6, 6.2), 2), "unit": "x10^9/L", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 20))}
        labs["alt"] = {"value": round(rng.uniform(16.0, 72.0), 0), "unit": "U/L", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 30))}
        labs["ast"] = {"value": round(rng.uniform(16.0, 68.0), 0), "unit": "U/L", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 30))}
        labs["bilirubin_total"] = {"value": round(rng.uniform(0.4, 1.4), 2), "unit": "mg/dL", "measured_at": _iso_days_ago(ref_dt, rng.randint(1, 30))}

    # Conditions: primary PRESENT + realistic comorbidities + explicit documented ABSENT vs undocumented
    conditions: list[dict[str, Any]] = [
        {"code": primary, "status": "PRESENT", "duration_days": rng.randint(120, 2400), "label": primary.replace("_", " ").title()}
    ]
    if primary in {"type_2_diabetes", "heart_failure", "chronic_kidney_disease"} and rng.random() < 0.6:
        conditions.append({"code": "hypertension", "status": "PRESENT", "duration_days": rng.randint(365, 3600)})

    # Chart completeness: ~45% of patients have comprehensive negative serology/exclusion review documented;
    # ~55% intentionally leave certain exclusion statuses undocumented to test abstention!
    comprehensive_chart = rng.random() < 0.45
    for exc_code in EXCLUSION_POOL:
        if exc_code == primary:
            continue
        if exc_code == "pregnancy" and sex == "MALE":
            conditions.append({"code": "pregnancy", "status": "ABSENT"})
            continue
        if exc_code == "lactation" and sex == "MALE":
            conditions.append({"code": "lactation", "status": "ABSENT"})
            continue
        roll = rng.random()
        if roll < 0.08:
            conditions.append({"code": exc_code, "status": "PRESENT", "days_since_event": rng.randint(15, 720)})
        elif comprehensive_chart or roll < 0.52:
            conditions.append({"code": exc_code, "status": "ABSENT"})
        # else undocumented (explicit missing history!)

    medications: list[dict[str, Any]] = []
    if primary == "type_2_diabetes":
        medications.append({"code": "metformin", "status": "PRESENT", "duration_days": rng.randint(60, 900)})
        if rng.random() < 0.35:
            medications.append({"code": "sglt2_inhibitor", "status": "PRESENT", "duration_days": rng.randint(45, 400)})
        if rng.random() < 0.2:
            medications.append({"code": "insulin", "status": "PRESENT", "days_since_last_dose": 0})
        elif comprehensive_chart:
            medications.append({"code": "insulin", "status": "ABSENT"})
    elif primary == "heart_failure":
        medications.append({"code": "beta_blocker", "status": "PRESENT", "duration_days": rng.randint(90, 1000)})
        medications.append({"code": "ace_inhibitor_arb", "status": "PRESENT", "duration_days": rng.randint(90, 1000)})
    elif primary in {"nsclc", "breast_cancer"}:
        if rng.random() < 0.4:
            medications.append({"code": "chemotherapy", "status": "PRESENT", "days_since_last_dose": rng.randint(10, 180)})
        elif comprehensive_chart:
            medications.append({"code": "chemotherapy", "status": "ABSENT"})
    elif primary == "rheumatoid_arthritis":
        medications.append({"code": "biologic_dmard", "status": "PRESENT", "duration_days": rng.randint(60, 600)})

    if rng.random() < 0.12:
        medications.append({"code": "systemic_corticosteroids", "status": "PRESENT", "days_since_last_dose": rng.randint(3, 45)})
    elif comprehensive_chart:
        medications.append({"code": "systemic_corticosteroids", "status": "ABSENT"})

    raw_profile = {
        "demographics": {"age_years": age_years, "sex": sex},
        "vitals": vitals,
        "labs": labs,
        "conditions": conditions,
        "medications": medications,
        "clinical_notes": (
            f"Synthetic patient {patient_code} ({split_name} split) presenting with {primary.replace('_', ' ')}."
        ),
    }
    normalized = normalize_patient_profile(raw_profile, reference_time=ref_dt)
    return {
        "patient_code": patient_code,
        "cohort": split_name,
        "age_years": age_years,
        "sex": sex,
        "raw_profile": raw_profile,
        "normalized_profile": normalized,
    }


def main() -> None:
    out_dir = ROOT / "data" / "synthetic_patients"
    out_dir.mkdir(parents=True, exist_ok=True)
    ref_dt = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)

    for split_name, count, seed in [("dev", 700, 202601), ("test", 500, 202699)]:
        rng = random.Random(seed)
        out_path = out_dir / f"patients_{split_name}.jsonl"
        with out_path.open("w", encoding="utf-8") as f:
            for idx in range(1, count + 1):
                rec = generate_patient(rng, idx, split_name, ref_dt)
                f.write(json.dumps(rec) + "\n")
        print(f"Generated {count} synthetic patients -> {out_path}")


if __name__ == "__main__":
    main()
