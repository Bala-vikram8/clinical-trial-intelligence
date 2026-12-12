from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Canonical lab unit mapping and conversion factors to canonical clinical units
CANONICAL_LAB_UNITS: dict[str, str] = {
    "hba1c": "%",
    "fpg": "mg/dL",
    "egfr": "mL/min/1.73m2",
    "creatinine": "mg/dL",
    "hemoglobin": "g/dL",
    "platelets": "x10^9/L",
    "anc": "x10^9/L",
    "alt": "U/L",
    "ast": "U/L",
    "bilirubin_total": "mg/dL",
    "lvef": "%",
    "sbp": "mmHg",
    "dbp": "mmHg",
    "ecog": "score",
    "ldl": "mg/dL",
    "potassium": "mmol/L",
    "fev1_pct": "%",
    "fev1_fvc": "%",
    "total_cholesterol": "mmol/L",
    "triglycerides": "mmol/L",
    "nt_probnp": "pg/mL",
    "bmi": "kg/m2",
    "weight": "kg",
    "height": "cm",
    "age": "years",
}

ULN_REFERENCE: dict[str, float] = {
    "alt": 40.0,
    "ast": 40.0,
    "bilirubin_total": 1.2,
}

LAB_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("hba1c", re.compile(r"\b(?:hba1c|a1c|hemoglobin\s*a1c|glycated\s*hemoglobin)\b", re.I)),
    ("fpg", re.compile(r"\b(?:fpg|fasting\s+plasma\s+glucose|fasting\s+blood\s+glucose|fasting\s+glucose)\b", re.I)),
    ("egfr", re.compile(r"\b(?:egfr|estimated\s+glomerular\s+filtration\s+rate|creatinine\s+clearance|crcl)\b", re.I)),
    ("creatinine", re.compile(r"\b(?:serum\s+creatinine|creatinine)\b(?!\s+clearance)", re.I)),
    ("hemoglobin", re.compile(r"\b(?:hemoglobin|hgb|hb)\b(?!\s*a1c)", re.I)),
    ("platelets", re.compile(r"\b(?:platelets?|platelet\s+count|plt)\b", re.I)),
    ("anc", re.compile(r"\b(?:anc|absolute\s+neutrophil\s+count|neutrophils?)\b", re.I)),
    ("alt", re.compile(r"\b(?:alt|sgpt|alanine\s+aminotransferase)\b", re.I)),
    ("ast", re.compile(r"\b(?:ast|sgot|aspartate\s+aminotransferase)\b", re.I)),
    ("bilirubin_total", re.compile(r"\b(?:total\s+bilirubin|bilirubin)\b", re.I)),
    ("lvef", re.compile(r"\b(?:lvef|left\s+ventricular\s+ejection\s+fraction|ejection\s+fraction)\b", re.I)),
    ("ecog", re.compile(r"\b(?:ecog(?:\s+performance\s+status)?|who\s+performance\s+(?:status|score))\b", re.I)),
    ("sbp", re.compile(r"\b(?:sbp|systolic\s+blood\s+pressure|systolic\s+bp)\b", re.I)),
    ("dbp", re.compile(r"\b(?:dbp|diastolic\s+blood\s+pressure|diastolic\s+bp)\b", re.I)),
    ("fev1_fvc", re.compile(r"\b(?:fev1/fvc(?:\s+ratio)?|post-?bronchodilator\s+ratio|fev1/forced\s+vital\s+capacity\s+ratio)\b", re.I)),
    ("fev1_pct", re.compile(r"\b(?:fev1(?:\s*%\s*predicted)?|post-?bronchodilator\s+fev1)\b(?!\s*/)", re.I)),
    ("total_cholesterol", re.compile(r"\b(?:total\s+cholesterol)\b", re.I)),
    ("triglycerides", re.compile(r"\b(?:serum\s+triglycerides|triglycerides)\b", re.I)),
    ("nt_probnp", re.compile(r"\b(?:nt-?probnp|bnp)\b", re.I)),
    ("ldl", re.compile(r"\b(?:ldl(?:-c)?|ldl\s+cholesterol)\b", re.I)),
    ("potassium", re.compile(r"\b(?:serum\s+potassium|potassium)\b", re.I)),
    ("bmi", re.compile(r"\b(?:bmi|body\s+mass\s+index)\b", re.I)),
    ("weight", re.compile(r"\b(?:body\s+weight|weight)\b", re.I)),
    ("age", re.compile(r"\b(?:age|aged)\b", re.I)),
]

CONDITION_SYNONYMS: dict[str, list[str]] = {
    "type_2_diabetes": ["type 2 diabetes mellitus", "type 2 diabetes", "type ii diabetes", "type 2 diabetic", "t2dm", "t2d", "non-insulin-dependent diabetes"],
    "type_1_diabetes": ["type 1 diabetes mellitus", "type 1 diabetes", "type i diabetes", "t1dm", "t1d", "insulin-dependent diabetes"],
    "diabetic_ketoacidosis": ["diabetic ketoacidosis", "ketoacidosis", "dka"],
    "heart_failure": ["congestive heart failure", "chronic heart failure", "heart failure", "hfref", "hfpef", "nyha class"],
    "myocardial_infarction": ["myocardial infarction", "acute coronary syndrome", "heart attack", "stemi", "nstemi"],
    "stroke": ["ischemic stroke", "hemorrhagic stroke", "cerebrovascular accident", "stroke", "cva", "transient ischemic attack", "tia"],
    "hypertension": ["uncontrolled hypertension", "arterial hypertension", "hypertension", "high blood pressure"],
    "atrial_fibrillation": ["atrial fibrillation", "afib"],
    "coronary_artery_disease": ["coronary artery disease", "ischemic heart disease", "cad"],
    "nsclc": ["non-small cell lung cancer", "non small cell lung cancer", "non-small cell lung carcinoma", "nsclc"],
    "sclc": ["small cell lung cancer", "sclc"],
    "breast_cancer": ["breast cancer", "breast carcinoma", "triple negative breast cancer", "tnbc"],
    "colorectal_cancer": ["colorectal cancer", "colon cancer", "rectal cancer"],
    "melanoma": ["melanoma"],
    "malignancy": ["active malignancy", "malignant tumor", "malignancy", "invasive cancer", "solid tumor", "history of cancer", "carcinoma"],
    "brain_metastases": ["brain metastases", "cns metastases", "leptomeningeal disease"],
    "copd": ["chronic obstructive pulmonary disease", "copd", "emphysema"],
    "asthma": ["bronchial asthma", "severe asthma", "asthma"],
    "chronic_kidney_disease": ["chronic kidney disease", "ckd", "end-stage renal disease", "esrd", "renal insufficiency", "dialysis"],
    "cirrhosis": ["decompensated liver cirrhosis", "liver cirrhosis", "cirrhosis", "hepatic impairment"],
    "hepatitis_b": ["chronic hepatitis b", "hepatitis b", "hbv", "hbsag"],
    "hepatitis_c": ["hepatitis c", "hcv"],
    "hiv": ["human immunodeficiency virus", "hiv", "aids"],
    "rheumatoid_arthritis": ["rheumatoid arthritis"],
    "psoriasis": ["plaque psoriasis", "psoriasis"],
    "crohns_disease": ["crohn's disease", "crohns disease"],
    "ulcerative_colitis": ["ulcerative colitis"],
    "lupus": ["systemic lupus erythematosus", "lupus"],
    "active_infection": ["active infection", "severe infection", "systemic infection", "sepsis", "active tuberculosis"],
    "pancreatitis": ["acute pancreatitis", "chronic pancreatitis", "pancreatitis"],
    "pregnancy": ["pregnant", "pregnancy"],
    "lactation": ["lactating", "breastfeeding", "nursing mother", "lactation"],
    "autoimmune_disease": ["autoimmune disease", "autoimmune hepatitis"],
    "seizure_disorder": ["seizure disorder", "uncontrolled epilepsy", "epilepsy", "seizures"],
    "substance_abuse": ["alcohol abuse", "drug abuse", "substance abuse", "substance use disorder"],
    "hyperlipidemia": ["hyperlipidemia", "hypercholesterolaemia", "hypercholesterolemia"],
    "obesity": ["obesity", "obese"],
    "smoking": ["active smoker", "current smoker", "smokers", "smoking"],
    "proteinuria": ["proteinuria"],
    "hemodialysis": ["hemodialysis", "haemodialysis"],
    "anemia": ["severe anemia", "anemia"],
    "severe_allergy": ["known hypersensitivity", "anaphylaxis", "severe allergy"],
}

MEDICATION_SYNONYMS: dict[str, list[str]] = {
    "metformin": ["metformin"],
    "insulin": ["insulin"],
    "sglt2_inhibitor": ["sglt2 inhibitor", "sglt2", "empagliflozin", "dapagliflozin", "canagliflozin"],
    "glp1_agonist": ["glp-1", "glp1", "semaglutide", "liraglutide", "dulaglutide", "tirzepatide"],
    "sulfonylurea": ["sulfonylurea", "glipizide", "glimepiride", "glyburide"],
    "systemic_corticosteroids": ["systemic corticosteroids", "corticosteroids", "prednisone", "dexamethasone", "steroids"],
    "chemotherapy": ["systemic chemotherapy", "chemotherapy", "cytotoxic therapy"],
    "immunotherapy": ["checkpoint inhibitor", "immunotherapy", "pembrolizumab", "nivolumab", "atezolizumab"],
    "immunosuppressant": ["immunosuppressant", "immunosuppressive therapy", "cyclosporine", "tacrolimus"],
    "anticoagulant": ["anticoagulant", "warfarin", "apixaban", "rivaroxaban"],
    "ace_inhibitor_arb": ["ace inhibitor", "angiotensin receptor blocker", "renin-angiotensin", "renin angiotensin", "arb", "lisinopril", "losartan", "sacubitril"],
    "beta_blocker": ["beta blocker", "beta-blocker", "carvedilol", "metoprolol", "bisoprolol"],
    "statin": ["statin", "atorvastatin", "rosuvastatin", "simvastatin"],
    "biologic_dmard": ["tnf inhibitor", "adalimumab", "etanercept", "methotrexate", "biologic"],
}

NEGATION_CUES_RE = re.compile(
    r"\b(?:no\s+(?:history\s+of|evidence\s+of|known|active|prior|current|clinical)?|absence\s+of|without|negative\s+for|free\s+of|not\s+(?:currently\s+)?(?:on|taking|receiving|diagnosed\s+with|having)|never\s+had|denies)\b",
    re.I,
)

PROCEDURAL_CONSENT_RE = re.compile(
    r"\b(?:written\s+(?:and\s+oral\s+)?informed\s+consent|signed\s+(?:written\s+)?informed\s+consent|"
    r"provide\s+informed\s+consent|able\s+to\s+give\s+consent|informed\s+written\s+consent|"
    r"volunteer\s+to\s+participate|willing(?:ness)?\s+to\s+participate|"
    r"willing\s+and\s+able\s+to\s+comply|comply\s+with\s+(?:all\s+)?study\s+(?:visits|procedures))\b",
    re.I,
)

UNSUPPORTED_FORCE_RE = re.compile(
    r"\b(?:investigator(?:'s)?\s+(?:judgment|discretion|opinion)|in\s+the\s+opinion\s+of\s+the\s+investigator|"
    r"life\s+expectancy|qtc[fb]?|braf|egfr\s+exon|alk\s+rearrangement|kras|child-pugh|"
    r"histologically\s+confirmed\s+rare|experimental\s+agent|investigational\s+(?:agent|drug|product)|"
    r"condition\s+other\s+than)\b",
    re.I,
)

TEMPORAL_WINDOW_RE = re.compile(
    r"(?:(within|in\s+the\s+(?:past|last)|prior\s+to|for\s+at\s+least|at\s+least|>=)\s+)?(\d+(?:\.\d+)?)\s+(days?|weeks?|months?|years?)",
    re.I,
)


def normalize_criterion_text(text: str) -> str:
    """Normalize unicode math operators, CT.gov markdown escapes, and whitespace."""
    s = text.replace(r"\>", ">").replace(r"\<", "<").replace(r"\^", "^").replace(r"\&", "&")
    s = s.replace(r"\[", "[").replace(r"\]", "]")
    s = s.replace(">/=", ">=").replace("</=", "<=")
    s = s.replace("≥", ">=").replace("≤", "<=").replace("×", "x")
    s = s.replace("–", "-").replace("—", "-").replace("−", "-")
    s = re.sub(r"\b10\^9\b|\b109\b", "10^9", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def convert_value_to_canonical(metric: str, value: float, raw_unit: str | None) -> tuple[float, str]:
    unit = (raw_unit or "").strip().lower()
    canonical = CANONICAL_LAB_UNITS.get(metric, unit or "unitless")

    if metric == "weight":
        if unit in {"lb", "lbs", "pound", "pounds"}:
            return round(value * 0.45359237, 4), "kg"
        return value, "kg"

    if metric == "height":
        if unit in {"m", "meter", "meters"}:
            return round(value * 100.0, 4), "cm"
        if unit in {"in", "inch", "inches"}:
            return round(value * 2.54, 4), "cm"
        if unit in {"ft", "foot", "feet"}:
            return round(value * 30.48, 4), "cm"
        return value, "cm"

    if metric == "fpg":
        if "mmol" in unit:
            return round(value * 18.0182, 4), "mg/dL"
        return value, "mg/dL"

    if metric == "hba1c":
        if "mmol" in unit:
            return round((value / 10.929) + 2.15, 4), "%"
        return value, "%"

    if metric == "creatinine":
        if "umol" in unit or "µmol" in unit:
            return round(value * 0.011312, 4), "mg/dL"
        return value, "mg/dL"

    if metric == "hemoglobin":
        if unit == "g/l":
            return round(value / 10.0, 4), "g/dL"
        return value, "g/dL"

    if metric in {"platelets", "anc"}:
        if ("/ul" in unit or "mm3" in unit or "µl" in unit) and value > 500:
            return round(value / 1000.0, 4), "x10^9/L"
        return value, "x10^9/L"

    if metric in {"alt", "ast", "bilirubin_total"}:
        if "uln" in unit:
            uln = ULN_REFERENCE[metric]
            return round(value * uln, 4), canonical
        if metric == "bilirubin_total" and ("umol" in unit or "µmol" in unit):
            return round(value * 0.05848, 4), "mg/dL"
        return value, canonical

    if metric == "age":
        if unit.startswith("month"):
            return round(value / 12.0, 4), "years"
        if unit.startswith("week"):
            return round(value / 52.1429, 4), "years"
        if unit.startswith("day"):
            return round(value / 365.25, 4), "years"
        return value, "years"

    return value, canonical


def duration_to_days(amount: float, unit: str) -> float:
    u = unit.lower()
    if u.startswith("year"):
        return round(amount * 365.25, 2)
    if u.startswith("month"):
        return round(amount * 30.4375, 2)
    if u.startswith("week"):
        return round(amount * 7.0, 2)
    return round(amount, 2)


@dataclass
class ChunkSpec:
    chunk_index: int
    section_type: str
    text: str
    char_start: int
    char_end: int


@dataclass
class CriterionSpec:
    criterion_index: int
    polarity: str  # INCLUSION | EXCLUSION
    raw_text: str
    normalized_text: str
    char_start: int
    char_end: int
    is_supported: bool
    unsupported_reason: str | None
    rule_ast: dict[str, Any]
    parse_confidence: float


def structure_aware_chunk_protocol(
    *,
    nct_id: str,
    title: str,
    brief_summary: str | None,
    conditions: list[str],
    interventions: list[str],
    raw_eligibility_text: str,
    sex: str | None = None,
    minimum_age_years: float | None = None,
    maximum_age_years: float | None = None,
) -> tuple[list[ChunkSpec], list[CriterionSpec]]:
    """Split protocol text into structure-aware chunks and parse criterion ASTs with exact verbatim spans."""
    chunks: list[ChunkSpec] = []
    idx = 0

    summary_parts = [f"Protocol {nct_id}: {title}"]
    if conditions:
        summary_parts.append(f"Conditions: {', '.join(conditions)}")
    if interventions:
        summary_parts.append(f"Interventions: {', '.join(interventions)}")
    if sex is not None or minimum_age_years is not None or maximum_age_years is not None:
        summary_parts.append(
            f"Structured Eligibility Limits: Sex={sex or 'ALL'}, MinAge={minimum_age_years}, MaxAge={maximum_age_years}"
        )
    if brief_summary:
        summary_parts.append(f"Summary: {brief_summary}")
    summary_text = "\n".join(summary_parts)
    chunks.append(
        ChunkSpec(
            chunk_index=idx,
            section_type="SUMMARY",
            text=summary_text,
            char_start=0,
            char_end=len(summary_text),
        )
    )
    idx += 1

    # Locate Inclusion and Exclusion sections in raw_eligibility_text
    inc_match = re.search(r"(?:key\s+)?inclusion\s+criteria\s*:?", raw_eligibility_text, re.I)
    exc_match = re.search(r"(?:key\s+)?exclusion\s+criteria\s*:?", raw_eligibility_text, re.I)

    sections: list[tuple[str, int, int]] = []
    if inc_match and exc_match and inc_match.start() < exc_match.start():
        sections.append(("INCLUSION", inc_match.start(), exc_match.start()))
        sections.append(("EXCLUSION", exc_match.start(), len(raw_eligibility_text)))
    elif inc_match and exc_match and exc_match.start() < inc_match.start():
        sections.append(("EXCLUSION", exc_match.start(), inc_match.start()))
        sections.append(("INCLUSION", inc_match.start(), len(raw_eligibility_text)))
    elif inc_match:
        sections.append(("INCLUSION", inc_match.start(), len(raw_eligibility_text)))
    elif exc_match:
        sections.append(("EXCLUSION", exc_match.start(), len(raw_eligibility_text)))
    elif raw_eligibility_text.strip():
        sections.append(("INCLUSION", 0, len(raw_eligibility_text)))

    for sec_type, s_start, s_end in sections:
        raw_sec = raw_eligibility_text[s_start:s_end]
        lead_ws = len(raw_sec) - len(raw_sec.lstrip())
        trail_ws = len(raw_sec) - len(raw_sec.rstrip())
        exact_s_start = s_start + lead_ws
        exact_s_end = s_end - trail_ws
        sec_text = raw_eligibility_text[exact_s_start:exact_s_end]
        if sec_text:
            chunks.append(
                ChunkSpec(
                    chunk_index=idx,
                    section_type=sec_type,
                    text=sec_text,
                    char_start=exact_s_start,
                    char_end=exact_s_end,
                )
            )
            idx += 1

    # Extract line-by-line / bulleted criteria inside each section with exact verbatim offsets
    criteria: list[CriterionSpec] = []
    c_idx = 0
    bullet_start_re = re.compile(r"^\s*(?:[-*•●◦]|\d+[.)]|[a-zA-Z][.)])\s+")
    heading_re = re.compile(r"^\s*(?:key\s+)?(?:inclusion|exclusion)\s+criteria\s*:?\s*$", re.I)

    for sec_type, s_start, s_end in sections:
        sec_slice = raw_eligibility_text[s_start:s_end]
        lines = sec_slice.splitlines(keepends=True)
        offset = s_start
        current_buf: list[str] = []
        current_start: int | None = None
        current_end: int = s_start

        def flush_current(
            section_polarity: str,
            buf: list[str],
            s_pos: int | None,
            end_pos: int,
        ) -> None:
            nonlocal c_idx, idx
            if not buf or s_pos is None:
                return
            raw_seg = raw_eligibility_text[s_pos:end_pos]
            lead_ws = len(raw_seg) - len(raw_seg.lstrip())
            exact_start = s_pos + lead_ws
            trimmed = raw_seg[lead_ws:]
            m_bullet = bullet_start_re.match(trimmed)
            if m_bullet:
                exact_start += m_bullet.end()
                trimmed = trimmed[m_bullet.end() :]
            trail_ws = len(trimmed) - len(trimmed.rstrip())
            exact_end = end_pos - trail_ws
            if exact_end <= exact_start:
                return
            exact_quote = raw_eligibility_text[exact_start:exact_end]
            collapsed = " ".join(exact_quote.split())
            if len(collapsed) >= 4 and not heading_re.match(collapsed):
                chunks.append(
                    ChunkSpec(
                        chunk_index=idx,
                        section_type="CRITERION",
                        text=exact_quote,
                        char_start=exact_start,
                        char_end=exact_end,
                    )
                )
                idx += 1
                parsed = parse_criterion_to_ast(collapsed, polarity=section_polarity)
                criteria.append(
                    CriterionSpec(
                        criterion_index=c_idx,
                        polarity=section_polarity,
                        raw_text=exact_quote,
                        normalized_text=normalize_criterion_text(collapsed),
                        char_start=exact_start,
                        char_end=exact_end,
                        is_supported=parsed["is_supported"],
                        unsupported_reason=parsed["unsupported_reason"],
                        rule_ast=parsed["ast"],
                        parse_confidence=parsed["confidence"],
                    )
                )
                c_idx += 1

        for line in lines:
            stripped = line.strip()
            line_len = len(line)
            if not stripped or heading_re.match(stripped):
                flush_current(sec_type, current_buf, current_start, current_end)
                current_buf = []
                current_start = None
                offset += line_len
                continue

            # Detect subheadings like "PegIFN contraindications:" or "General Criteria:"
            if stripped.endswith(":") and len(stripped) < 60 and not re.search(r"\d", stripped):
                flush_current(sec_type, current_buf, current_start, current_end)
                current_buf = []
                current_start = None
                offset += line_len
                continue

            if bullet_start_re.match(line):
                flush_current(sec_type, current_buf, current_start, current_end)
                current_start = offset
                current_buf = [stripped]
                current_end = offset + line_len
            else:
                if current_start is None:
                    current_start = offset
                    current_buf = [stripped]
                    current_end = offset + line_len
                else:
                    current_buf.append(stripped)
                    current_end = offset + line_len
            offset += line_len

        flush_current(sec_type, current_buf, current_start, current_end)

    return chunks, criteria


def _extract_numeric_constraints(text: str, metric: str) -> list[dict[str, Any]]:
    """Extract typed numeric comparison constraints for a recognized lab/vital/demographic metric."""
    norm = normalize_criterion_text(text)
    constraints: list[dict[str, Any]] = []

    # Unit regex fragment tailored safely so BMI never matches standalone kg weight
    unit_pat = (
        r"(%|mmol/mol|mg/dl|mmol/l|umol/l|µmol/l|ml/min(?:/1\.73\s*m2)?|g/dl|g/l|u/l|"
        r"x\s*uln|uln|kg/m2|kg/m\^2|kg/m²|kg|lbs?|pounds?|mmhg|pg/ml|years?|yrs?|months?|x10\^9/l|/ul)?"
    )

    # 1) Range pattern: between X and Y | X to Y | X - Y (avoid negative sign collisions)
    range_re = re.compile(
        rf"(?:between\s+|from\s+)?(\d+(?:\.\d+)?)\s*{unit_pat}\s*(?:to|and|-)\s*(\d+(?:\.\d+)?)\s*{unit_pat}",
        re.I,
    )
    # Search near the metric keyword window
    metric_pat = next((pat for name, pat in LAB_PATTERNS if name == metric), None)
    if metric_pat is None:
        return constraints

    for m in metric_pat.finditer(norm):
        window = norm[max(0, m.start() - 25) : min(len(norm), m.end() + 90)]
        after = norm[m.end() : min(len(norm), m.end() + 85)]
        before = norm[max(0, m.start() - 35) : m.start()]

        # Guard against BMI/weight confusion (Incident #4 prevention):
        # If metric == "weight", skip if window mentions kg/m2 or bmi; if metric == "bmi", ignore standalone kg without /m2
        if metric == "weight" and re.search(r"kg/m|bmi|body\s+mass\s+index", window, re.I):
            continue

        rm = range_re.search(after)
        if rm:
            v1, u1, v2, u2 = float(rm.group(1)), rm.group(2), float(rm.group(3)), rm.group(4)
            unit_choice = u2 or u1
            if metric == "bmi" and unit_choice and unit_choice.lower() in {"kg", "lb", "lbs"}:
                unit_choice = "kg/m2"
            c1, canon_u = convert_value_to_canonical(metric, v1, unit_choice)
            c2, _ = convert_value_to_canonical(metric, v2, unit_choice)
            low, high = min(c1, c2), max(c1, c2)
            constraints.append({"type": "NUMERIC", "metric": metric, "op": ">=", "value": low, "unit": canon_u})
            constraints.append({"type": "NUMERIC", "metric": metric, "op": "<=", "value": high, "unit": canon_u})
            return constraints

        # Check explicit compound bounds like ">= 7.0% and <= 10.5%"
        op_pat = re.compile(
            rf"(>=|<=|>|<|=|at\s+least|at\s+most|no\s+more\s+than|no\s+less\s+than|not\s+less\s+than|"
            rf"equal\s+to\s+or\s+above|equal\s+to\s+or\s+below|"
            rf"greater\s+than\s+or\s+equal\s+to|less\s+than\s+or\s+equal\s+to|"
            rf"greater\s+than|more\s+than|older\s+than|above|over|less\s+than|younger\s+than|below|under)\s*"
            rf"(\d+(?:\.\d+)?)\s*{unit_pat}",
            re.I,
        )
        found_ops = list(op_pat.finditer(after))
        if not found_ops and metric == "age":
            found_ops = list(op_pat.finditer(before + " " + after))

        if found_ops:
            for om in found_ops:
                raw_op = re.sub(r"\s+", " ", om.group(1).lower().strip())
                raw_val = float(om.group(2))
                raw_u = om.group(3)
                if metric == "bmi" and raw_u and raw_u.lower() in {"kg", "lb", "lbs"}:
                    # Reject mislabeled weight unit unless clearly BMI range
                    continue
                op_map = {
                    ">=": ">=",
                    "at least": ">=",
                    "no less than": ">=",
                    "not less than": ">=",
                    "equal to or above": ">=",
                    "greater than or equal to": ">=",
                    "<=": "<=",
                    "at most": "<=",
                    "no more than": "<=",
                    "equal to or below": "<=",
                    "less than or equal to": "<=",
                    ">": ">",
                    "greater than": ">",
                    "more than": ">",
                    "older than": ">",
                    "above": ">",
                    "over": ">",
                    "<": "<",
                    "less than": "<",
                    "younger than": "<",
                    "below": "<",
                    "under": "<",
                    "=": "==",
                }
                op = op_map.get(raw_op, ">=")
                canon_val, canon_u = convert_value_to_canonical(metric, raw_val, raw_u)
                constraints.append(
                    {"type": "NUMERIC", "metric": metric, "op": op, "value": canon_val, "unit": canon_u}
                )
            if constraints:
                return constraints

        # Special ECOG phrasing: "ECOG 0 or 1", "ECOG 0-1", "ECOG score of 0, 1, or 2"
        if metric == "ecog":
            ecog_m = re.search(r"\b([0-4])\s*(?:or|to|-|,)\s*([0-4])\b", after)
            if ecog_m:
                hi = max(int(ecog_m.group(1)), int(ecog_m.group(2)))
                constraints.append({"type": "NUMERIC", "metric": "ecog", "op": "<=", "value": float(hi), "unit": "score"})
                return constraints
            ecog_single = re.search(r"\b([0-4])\b", after)
            if ecog_single:
                constraints.append(
                    {"type": "NUMERIC", "metric": "ecog", "op": "<=", "value": float(ecog_single.group(1)), "unit": "score"}
                )
                return constraints

    return constraints


def _extract_temporal_days(text: str) -> tuple[str | None, float | None]:
    """Extract temporal constraint mode ('WITHIN' vs 'MIN_DURATION') and duration in days."""
    m = TEMPORAL_WINDOW_RE.search(text)
    if not m:
        return None, None
    cue = (m.group(1) or "").lower()
    amount = float(m.group(2))
    unit = m.group(3)
    days = duration_to_days(amount, unit)
    if any(k in cue for k in ["at least", "for at least", ">="]):
        return "MIN_DURATION", days
    if any(k in cue for k in ["within", "past", "last", "prior"]):
        return "WITHIN", days
    # Infer from surrounding phrasing
    prefix = text[: m.start()].lower()
    if any(k in prefix for k in ["for at least", "duration of", "stable", "diagnosed"]):
        return "MIN_DURATION", days
    if any(k in prefix for k in ["within", "past", "last", "previous", "prior"]):
        return "WITHIN", days
    return "WITHIN", days


def _match_terms_in_clause(clause: str, vocab: dict[str, list[str]]) -> list[str]:
    low = clause.lower()
    matched: list[str] = []
    for canonical, synonyms in vocab.items():
        for syn in synonyms:
            if re.search(rf"\b{re.escape(syn)}\b", low):
                matched.append(canonical)
                break
    return matched


def parse_criterion_to_ast(raw_text: str, polarity: str = "INCLUSION") -> dict[str, Any]:
    """Deterministically parse a single clinical criterion sentence into a typed Boolean AST.

    Any clause containing unsupported biomarkers, investigator discretion, or unrecognized
    clinical logic is explicitly tagged UNSUPPORTED so it triggers human review rather than
    silently disappearing.
    """
    norm = normalize_criterion_text(raw_text)

    if PROCEDURAL_CONSENT_RE.search(norm):
        return {
            "is_supported": False,
            "unsupported_reason": "Procedural consent or protocol compliance requires human coordinator verification.",
            "confidence": 0.95,
            "ast": {
                "type": "PROCEDURAL_CONSENT",
                "raw_text": raw_text,
                "reason": "Informed consent / study visit compliance cannot be auto-verified from static records.",
            },
        }

    if UNSUPPORTED_FORCE_RE.search(norm):
        return {
            "is_supported": False,
            "unsupported_reason": "Contains subjective investigator judgment or specialized genomic/cardiac rule requiring clinician review.",
            "confidence": 0.25,
            "ast": {
                "type": "UNSUPPORTED",
                "raw_text": raw_text,
                "reason": "Subjective or specialized biomarker/ECG requirement outside deterministic parser scope.",
            },
        }

    # Check if compound conjunction splits the criterion into explicit AND / OR clauses
    # Split on top-level "; " or " AND " first
    and_parts = [p.strip() for p in re.split(r"\s*;\s*|\s+\band\b\s+(?=[A-Za-z])", norm) if p.strip()]
    # Protect numeric ranges like "between 18 and 75" from splitting on "and"
    if re.search(r"\bbetween\s+\d+(?:\.\d+)?\s*(?:%|mg/dl|kg/m2|years?)?\s+and\s+\d+", norm, re.I):
        and_parts = [norm]

    if len(and_parts) > 1:
        sub_nodes = []
        all_supported = True
        reasons = []
        for part in and_parts:
            sub = _parse_single_clause(part)
            if not sub["is_supported"]:
                all_supported = False
                if sub["unsupported_reason"]:
                    reasons.append(sub["unsupported_reason"])
            sub_nodes.append(sub["ast"])
        return {
            "is_supported": all_supported,
            "unsupported_reason": "; ".join(reasons) if reasons else None,
            "confidence": 0.9 if all_supported else 0.4,
            "ast": {"type": "AND", "children": sub_nodes},
        }

    return _parse_single_clause(norm)


def _parse_single_clause(clause: str) -> dict[str, Any]:
    predicates: list[dict[str, Any]] = []
    temporal_mode, temporal_days = _extract_temporal_days(clause)

    # 1) Numeric lab / demographic / anthropometric predicates
    for metric, pat in LAB_PATTERNS:
        if pat.search(clause):
            extracted = _extract_numeric_constraints(clause, metric)
            if extracted:
                for c in extracted:
                    if temporal_mode == "WITHIN" and temporal_days is not None and metric not in {"age"}:
                        c["max_age_days"] = temporal_days
                    predicates.append(c)

    # 2) Sex constraint if standalone demographic clause
    if re.search(r"\b(?:male\s+or\s+female|both\s+sexes|all\s+sexes)\b", clause, re.I):
        predicates.append({"type": "SEX", "allowed": ["MALE", "FEMALE", "OTHER"]})
    elif re.search(r"\b(?:female\s+(?:subjects?|patients?|participants?)|women\s+only)\b", clause, re.I):
        predicates.append({"type": "SEX", "allowed": ["FEMALE"]})
    elif re.search(r"\b(?:male\s+(?:subjects?|patients?|participants?)|men\s+only)\b", clause, re.I):
        predicates.append({"type": "SEX", "allowed": ["MALE"]})

    # 3) Condition & Medication predicates with negation scope awareness
    matched_conditions = _match_terms_in_clause(clause, CONDITION_SYNONYMS)
    matched_meds = _match_terms_in_clause(clause, MEDICATION_SYNONYMS)

    has_negation = bool(NEGATION_CUES_RE.search(clause))
    # Handle "except ..." exclusion sub-clause carefully by marking complex exception unsupported if ambiguous
    if re.search(r"\b(?:except|other\s+than)\b", clause, re.I):
        return {
            "is_supported": False,
            "unsupported_reason": "Contains clinical exception sub-clause requiring human verification.",
            "confidence": 0.4,
            "ast": {"type": "UNSUPPORTED", "raw_text": clause, "reason": "Parenthetical/except clause."},
        }

    concept_nodes: list[dict[str, Any]] = []
    for cond in matched_conditions:
        node: dict[str, Any] = {"type": "CONDITION", "canonical": cond}
        if temporal_mode and temporal_days is not None:
            node["temporal_mode"] = temporal_mode
            node["days"] = temporal_days
        concept_nodes.append(node)

    for med in matched_meds:
        node = {"type": "MEDICATION", "canonical": med}
        if temporal_mode and temporal_days is not None:
            node["temporal_mode"] = temporal_mode
            node["days"] = temporal_days
        concept_nodes.append(node)

    if concept_nodes:
        # Check if concept list is connected by "or" / comma list (e.g., "history of MI, stroke, or heart failure")
        is_or_list = len(concept_nodes) > 1 and bool(re.search(r"\bor\b|,", clause, re.I))
        combined_concepts: dict[str, Any]
        if len(concept_nodes) == 1:
            combined_concepts = concept_nodes[0]
        elif is_or_list:
            combined_concepts = {"type": "OR", "children": concept_nodes}
        else:
            combined_concepts = {"type": "AND", "children": concept_nodes}

        if has_negation:
            combined_concepts = {"type": "NOT", "child": combined_concepts}
        predicates.append(combined_concepts)

    if not predicates:
        return {
            "is_supported": False,
            "unsupported_reason": "No deterministic rule pattern matched; routed for human clinician review.",
            "confidence": 0.2,
            "ast": {
                "type": "UNSUPPORTED",
                "raw_text": clause,
                "reason": "Unparsed clinical eligibility criterion.",
            },
        }

    if len(predicates) == 1:
        return {
            "is_supported": True,
            "unsupported_reason": None,
            "confidence": 0.95,
            "ast": predicates[0],
        }

    # If multiple predicates are joined by explicit "or" (e.g. "SBP >= 150 or DBP >= 100"), combine with OR
    if re.search(r"\s+\bor\b\s+", clause, re.I) and all(p.get("type") == "NUMERIC" for p in predicates):
        return {
            "is_supported": True,
            "unsupported_reason": None,
            "confidence": 0.9,
            "ast": {"type": "OR", "children": predicates},
        }

    return {
        "is_supported": True,
        "unsupported_reason": None,
        "confidence": 0.9,
        "ast": {"type": "AND", "children": predicates},
    }
