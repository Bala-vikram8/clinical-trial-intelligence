from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.services.criterion_parser import convert_value_to_canonical


def normalize_patient_profile(raw: dict[str, Any], reference_time: datetime | None = None) -> dict[str, Any]:
    """Normalize heterogeneous clinical units, compute BMI, and index conditions, meds, and labs.

    Preserves missingness explicitly: missing labs or undocumented condition statuses are NEVER
    fabricated as negative findings.
    """
    ref_dt = reference_time or datetime.now(UTC)
    demographics = raw.get("demographics", {})
    age_years = float(demographics.get("age_years", 0.0))
    sex = str(demographics.get("sex", "UNKNOWN")).upper()

    vitals = raw.get("vitals", {})
    weight_raw = vitals.get("weight")
    height_raw = vitals.get("height")
    bmi_raw = vitals.get("bmi")

    weight_kg: float | None = None
    if isinstance(weight_raw, dict) and weight_raw.get("value") is not None:
        weight_kg, _ = convert_value_to_canonical("weight", float(weight_raw["value"]), weight_raw.get("unit"))

    height_cm: float | None = None
    if isinstance(height_raw, dict) and height_raw.get("value") is not None:
        height_cm, _ = convert_value_to_canonical("height", float(height_raw["value"]), height_raw.get("unit"))

    bmi_val: float | None = None
    if isinstance(bmi_raw, dict) and bmi_raw.get("value") is not None:
        bmi_val = float(bmi_raw["value"])
    elif isinstance(bmi_raw, (int, float)):
        bmi_val = float(bmi_raw)
    elif weight_kg is not None and height_cm is not None and height_cm > 0:
        height_m = height_cm / 100.0
        bmi_val = round(weight_kg / (height_m * height_m), 2)

    normalized_labs: dict[str, dict[str, Any]] = {}
    if bmi_val is not None:
        normalized_labs["bmi"] = {"value": bmi_val, "unit": "kg/m2", "age_days": 0.0, "source": "computed_or_vital"}
    if weight_kg is not None:
        normalized_labs["weight"] = {"value": weight_kg, "unit": "kg", "age_days": 0.0, "source": "vital"}
    if height_cm is not None:
        normalized_labs["height"] = {"value": height_cm, "unit": "cm", "age_days": 0.0, "source": "vital"}
    normalized_labs["age"] = {"value": age_years, "unit": "years", "age_days": 0.0, "source": "demographics"}

    for vital_key in ("sbp", "dbp", "lvef", "ecog", "fev1_pct"):
        v_obj = vitals.get(vital_key)
        if isinstance(v_obj, dict) and v_obj.get("value") is not None:
            val, u = convert_value_to_canonical(vital_key, float(v_obj["value"]), v_obj.get("unit"))
            age_days = _compute_age_days(v_obj.get("measured_at"), ref_dt)
            normalized_labs[vital_key] = {"value": val, "unit": u, "age_days": age_days, "raw": v_obj}
        elif isinstance(v_obj, (int, float)):
            val, u = convert_value_to_canonical(vital_key, float(v_obj), None)
            normalized_labs[vital_key] = {"value": val, "unit": u, "age_days": None, "raw": v_obj}

    for lab_key, lab_obj in (raw.get("labs") or {}).items():
        if not isinstance(lab_obj, dict) or lab_obj.get("value") is None:
            continue
        canon_key = lab_key.lower()
        val, u = convert_value_to_canonical(canon_key, float(lab_obj["value"]), lab_obj.get("unit"))
        age_days = _compute_age_days(lab_obj.get("measured_at"), ref_dt)
        normalized_labs[canon_key] = {
            "value": val,
            "unit": u,
            "age_days": age_days,
            "raw_value": lab_obj.get("value"),
            "raw_unit": lab_obj.get("unit"),
            "measured_at": lab_obj.get("measured_at"),
        }

    # Index conditions: status must be explicitly PRESENT or ABSENT; missing stays undocumented
    conditions_map: dict[str, dict[str, Any]] = {}
    for cond_item in raw.get("conditions") or []:
        if isinstance(cond_item, str):
            conditions_map[cond_item.lower()] = {"status": "PRESENT", "duration_days": None, "days_since_event": None}
        elif isinstance(cond_item, dict):
            code = str(cond_item.get("code", "")).lower().strip()
            if not code:
                continue
            status = str(cond_item.get("status", "PRESENT")).upper()
            duration_days = cond_item.get("duration_days")
            days_since_event = cond_item.get("days_since_event")
            if duration_days is None and cond_item.get("onset_date"):
                duration_days = _compute_age_days(cond_item.get("onset_date"), ref_dt)
            if days_since_event is None and cond_item.get("event_date"):
                days_since_event = _compute_age_days(cond_item.get("event_date"), ref_dt)
            conditions_map[code] = {
                "status": status,
                "duration_days": duration_days,
                "days_since_event": days_since_event,
                "label": cond_item.get("label") or code,
            }

    # Index medications: status PRESENT (active/recent) or ABSENT (explicitly documented none)
    medications_map: dict[str, dict[str, Any]] = {}
    for med_item in raw.get("medications") or []:
        if isinstance(med_item, str):
            medications_map[med_item.lower()] = {"status": "PRESENT", "duration_days": None, "days_since_last_dose": 0.0}
        elif isinstance(med_item, dict):
            code = str(med_item.get("code", "")).lower().strip()
            if not code:
                continue
            status = str(med_item.get("status", "PRESENT")).upper()
            medications_map[code] = {
                "status": status,
                "duration_days": med_item.get("duration_days"),
                "days_since_last_dose": med_item.get("days_since_last_dose"),
                "label": med_item.get("label") or code,
            }

    # Build rich clinical query text for MedCPT Query Encoder + BM25
    present_conds = [(v.get("label") or k).replace("_", " ") for k, v in conditions_map.items() if v.get("status") == "PRESENT"]
    present_meds = [(v.get("label") or k).replace("_", " ") for k, v in medications_map.items() if v.get("status") == "PRESENT"]
    lab_summary = ", ".join(
        f"{k.upper()} {info['value']} {info['unit']}"
        for k, info in sorted(normalized_labs.items())
        if k not in {"age"}
    )
    query_summary = (
        f"Patient age {int(age_years)} years {sex.lower()}. "
        f"Diagnoses: {', '.join(present_conds) if present_conds else 'none documented'}. "
        f"Medications: {', '.join(present_meds) if present_meds else 'none documented'}. "
        f"Labs and vitals: {lab_summary if lab_summary else 'unavailable'}."
    )
    lexical_parts = [c for c in present_conds] + [m for m in present_meds]
    notes_str = str(raw.get("clinical_notes") or "").strip()
    if notes_str:
        lexical_parts.append(notes_str)
    lexical_query = " ".join(lexical_parts).strip() or query_summary

    return {
        "age_years": age_years,
        "sex": sex,
        "labs": normalized_labs,
        "conditions": conditions_map,
        "medications": medications_map,
        "clinical_notes": notes_str,
        "query_summary": query_summary,
        "lexical_query": lexical_query,
    }


def _compute_age_days(date_str: str | None, ref_dt: datetime) -> float | None:
    if not date_str:
        return None
    try:
        parsed = datetime.fromisoformat(str(date_str).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        delta = ref_dt - parsed
        return round(max(0.0, delta.total_seconds() / 86400.0), 2)
    except ValueError:
        return None
