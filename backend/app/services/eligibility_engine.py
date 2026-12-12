from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.core.telemetry import metrics_registry


class EvidenceVerificationError(RuntimeError):
    """Raised when a generated citation cannot be verified against stored protocol source chunks."""


@dataclass
class CriterionEvalResult:
    criterion_id: UUID | None
    polarity: str
    raw_text: str
    rule_summary: str
    status: str  # MET | NOT_MET | UNKNOWN | UNSUPPORTED | NEEDS_CONSENT_VERIFICATION
    patient_evidence: dict[str, Any]
    citation_chunk_id: UUID | None
    citation_verified: bool
    reason: str
    missing_items: list[dict[str, Any]] = field(default_factory=list)
    citation_protocol_version_id: UUID | None = None
    citation_char_start: int | None = None
    citation_char_end: int | None = None
    citation_verification_error: str | None = None


@dataclass
class ProtocolScreeningResult:
    outcome: str  # POTENTIALLY_ELIGIBLE | INELIGIBLE | INSUFFICIENT_EVIDENCE
    matched_inclusion_count: int
    failed_inclusion_count: int
    triggered_exclusion_count: int
    unknown_count: int
    unsupported_count: int
    requires_human_review: bool
    review_reasons: list[str]
    missing_checklist: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    citation_verified: bool
    criterion_results: list[CriterionEvalResult]


def _eval_numeric(node: dict[str, Any], profile: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    metric = str(node["metric"])
    op = str(node["op"])
    target = float(node["value"])
    unit = str(node.get("unit", ""))
    max_age_days = node.get("max_age_days")

    lab = (profile.get("labs") or {}).get(metric)
    if not lab or lab.get("value") is None:
        return (
            "UNKNOWN",
            {"metric": metric, "observed": None, "expected": f"{op} {target} {unit}"},
            f"Missing measurement for {metric.upper()}; cannot assume value satisfies {op} {target} {unit}.",
            [{"item": metric, "kind": "lab_or_vital", "required": f"{metric} {op} {target} {unit}", "reason": "Missing from patient chart"}],
        )

    observed = float(lab["value"])
    age_days = lab.get("age_days")
    if max_age_days is not None:
        if age_days is None:
            return (
                "UNKNOWN",
                {"metric": metric, "observed": observed, "unit": lab.get("unit"), "age_days": None},
                f"{metric.upper()} measurement ({observed} {lab.get('unit')}) lacks timestamp for {max_age_days}-day recency window.",
                [{"item": f"{metric}_date", "kind": "temporal", "required": f"Within {max_age_days} days", "reason": "Measurement date missing"}],
            )
        if age_days > float(max_age_days):
            return (
                "FALSE",
                {"metric": metric, "observed": observed, "unit": lab.get("unit"), "age_days": age_days},
                f"{metric.upper()} measurement is {age_days} days old, exceeding {max_age_days}-day window.",
                [{"item": f"{metric}_repeat", "kind": "temporal", "required": f"Repeat within {max_age_days} days", "reason": "Measurement stale"}],
            )

    passed = False
    if op == ">=":
        passed = observed >= target
    elif op == "<=":
        passed = observed <= target
    elif op == ">":
        passed = observed > target
    elif op == "<":
        passed = observed < target
    elif op == "==":
        passed = abs(observed - target) < 1e-6

    truth = "TRUE" if passed else "FALSE"
    evidence = {
        "metric": metric,
        "observed": observed,
        "unit": lab.get("unit", unit),
        "raw_value": lab.get("raw_value", observed),
        "raw_unit": lab.get("raw_unit", lab.get("unit", unit)),
        "expected": f"{op} {target} {unit}".strip(),
    }
    reason = f"Observed {metric.upper()} = {observed} {evidence['unit']} ({'satisfies' if passed else 'fails'} {op} {target} {unit})."
    return truth, evidence, reason, []


def _eval_sex(node: dict[str, Any], profile: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    allowed = {s.upper() for s in node.get("allowed", ["ALL"])}
    sex = str(profile.get("sex", "UNKNOWN")).upper()
    if sex == "UNKNOWN":
        return (
            "UNKNOWN",
            {"sex": sex, "allowed": sorted(allowed)},
            "Patient sex is undocumented.",
            [{"item": "sex", "kind": "demographics", "required": f"Sex in {sorted(allowed)}", "reason": "Undocumented demographics"}],
        )
    if "ALL" in allowed or sex in allowed:
        return "TRUE", {"sex": sex, "allowed": sorted(allowed)}, f"Sex '{sex}' matches allowed {sorted(allowed)}.", []
    return "FALSE", {"sex": sex, "allowed": sorted(allowed)}, f"Sex '{sex}' is outside allowed {sorted(allowed)}.", []


def _eval_condition_or_med(
    node: dict[str, Any], profile: dict[str, Any], bucket: str
) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    canonical = str(node["canonical"])
    temporal_mode = node.get("temporal_mode")
    days = node.get("days")

    records = profile.get(bucket) or {}
    rec = records.get(canonical)
    if rec is None:
        return (
            "UNKNOWN",
            {bucket: canonical, "status": "UNDOCUMENTED"},
            f"No documented status for '{canonical.replace('_', ' ')}'; undocumented history is never treated as confirmed negative.",
            [
                {
                    "item": canonical,
                    "kind": bucket,
                    "required": f"Confirm presence or explicit absence of {canonical.replace('_', ' ')}",
                    "reason": "Undocumented clinical history",
                }
            ],
        )

    rec_status = str(rec.get("status", "UNKNOWN")).upper()
    if rec_status == "ABSENT":
        return (
            "FALSE",
            {bucket: canonical, "status": "ABSENT"},
            f"Chart explicitly documents absence of {canonical.replace('_', ' ')}.",
            [],
        )
    if rec_status != "PRESENT":
        return (
            "UNKNOWN",
            {bucket: canonical, "status": rec_status},
            f"Ambiguous status '{rec_status}' for {canonical.replace('_', ' ')}.",
            [{"item": canonical, "kind": bucket, "required": "Clarify chart status", "reason": "Ambiguous status"}],
        )

    # Record is PRESENT — check temporal requirements if specified
    if temporal_mode == "MIN_DURATION" and days is not None:
        dur = rec.get("duration_days")
        if dur is None:
            return (
                "UNKNOWN",
                {bucket: canonical, "status": "PRESENT", "duration_days": None, "required_min_days": days},
                f"{canonical.replace('_', ' ')} is present, but onset/therapy duration is missing (requires >= {days} days).",
                [{"item": f"{canonical}_duration", "kind": "temporal", "required": f">= {days} days", "reason": "Missing onset/duration"}],
            )
        if float(dur) >= float(days):
            return (
                "TRUE",
                {bucket: canonical, "status": "PRESENT", "duration_days": dur, "required_min_days": days},
                f"{canonical.replace('_', ' ')} duration {dur} days meets >= {days} days.",
                [],
            )
        return (
            "FALSE",
            {bucket: canonical, "status": "PRESENT", "duration_days": dur, "required_min_days": days},
            f"{canonical.replace('_', ' ')} duration {dur} days is less than required {days} days.",
            [],
        )

    if temporal_mode == "WITHIN" and days is not None:
        since = rec.get("days_since_event") if bucket == "conditions" else rec.get("days_since_last_dose")
        if since is None:
            return (
                "UNKNOWN",
                {bucket: canonical, "status": "PRESENT", "days_since": None, "window_days": days},
                f"{canonical.replace('_', ' ')} recorded without event/last-dose date for {days}-day window.",
                [{"item": f"{canonical}_event_date", "kind": "temporal", "required": f"Date relative to {days}-day window", "reason": "Missing event date"}],
            )
        if float(since) <= float(days):
            return (
                "TRUE",
                {bucket: canonical, "status": "PRESENT", "days_since": since, "window_days": days},
                f"{canonical.replace('_', ' ')} occurred {since} days ago (within {days}-day window).",
                [],
            )
        return (
            "FALSE",
            {bucket: canonical, "status": "PRESENT", "days_since": since, "window_days": days},
            f"{canonical.replace('_', ' ')} occurred {since} days ago (outside {days}-day window).",
            [],
        )

    return (
        "TRUE",
        {bucket: canonical, "status": "PRESENT"},
        f"Chart documents {canonical.replace('_', ' ')} as present.",
        [],
    )


def evaluate_ast(node: dict[str, Any], profile: dict[str, Any]) -> tuple[str, dict[str, Any], str, list[dict[str, Any]]]:
    """Evaluate a criterion AST under Kleene three-valued logic (TRUE, FALSE, UNKNOWN, UNSUPPORTED)."""
    ntype = str(node.get("type", "UNSUPPORTED"))

    if ntype == "PROCEDURAL_CONSENT":
        return (
            "PROCEDURAL_CONSENT",
            {"type": "PROCEDURAL_CONSENT"},
            str(node.get("reason", "Requires signed informed consent verification.")),
            [{"item": "informed_consent", "kind": "procedural", "required": "Signed informed consent", "reason": "Pre-enrollment coordinator step"}],
        )

    if ntype == "UNSUPPORTED":
        return (
            "UNSUPPORTED",
            {"type": "UNSUPPORTED"},
            str(node.get("reason", "Criterion outside deterministic parser coverage; requires clinician review.")),
            [{"item": "clinician_criterion_review", "kind": "unsupported_criterion", "required": str(node.get("raw_text", "")), "reason": "Unsupported deterministic criterion"}],
        )

    if ntype == "NUMERIC":
        return _eval_numeric(node, profile)

    if ntype == "SEX":
        return _eval_sex(node, profile)

    if ntype == "CONDITION":
        return _eval_condition_or_med(node, profile, "conditions")

    if ntype == "MEDICATION":
        return _eval_condition_or_med(node, profile, "medications")

    if ntype == "NOT":
        child_truth, ev, reason, missing = evaluate_ast(node["child"], profile)
        if child_truth == "TRUE":
            return "FALSE", {"negated": ev}, f"Negated check failed ({reason})", missing
        if child_truth == "FALSE":
            return "TRUE", {"negated": ev}, f"Negated check satisfied ({reason})", []
        return child_truth, {"negated": ev}, reason, missing

    if ntype == "AND":
        children = node.get("children", [])
        child_results = [evaluate_ast(c, profile) for c in children]
        all_ev = [r[1] for r in child_results]
        all_reasons = [r[2] for r in child_results]
        all_missing = [m for r in child_results for m in r[3]]
        truths = [r[0] for r in child_results]
        if "FALSE" in truths:
            return "FALSE", {"and": all_ev}, " | ".join(all_reasons), []
        if "UNSUPPORTED" in truths:
            return "UNSUPPORTED", {"and": all_ev}, " | ".join(all_reasons), all_missing
        if "UNKNOWN" in truths:
            return "UNKNOWN", {"and": all_ev}, " | ".join(all_reasons), all_missing
        return "TRUE", {"and": all_ev}, " | ".join(all_reasons), []

    if ntype == "OR":
        children = node.get("children", [])
        child_results = [evaluate_ast(c, profile) for c in children]
        all_ev = [r[1] for r in child_results]
        all_reasons = [r[2] for r in child_results]
        all_missing = [m for r in child_results for m in r[3]]
        truths = [r[0] for r in child_results]
        if "TRUE" in truths:
            return "TRUE", {"or": all_ev}, " | ".join(all_reasons), []
        if "UNSUPPORTED" in truths:
            return "UNSUPPORTED", {"or": all_ev}, " | ".join(all_reasons), all_missing
        if "UNKNOWN" in truths:
            return "UNKNOWN", {"or": all_ev}, " | ".join(all_reasons), all_missing
        return "FALSE", {"or": all_ev}, " | ".join(all_reasons), []

    return "UNSUPPORTED", {"type": ntype}, "Unknown AST node type.", []


def verify_citation_detailed(
    *,
    citation: dict[str, Any],
    nct_id: str,
    protocol_version_id: UUID,
    chunk_lookup: dict[UUID, Any],
    raw_eligibility_text: str,
    require_offsets: bool = False,
) -> tuple[bool, str | None]:
    """Strictly verify that a citation matches protocol version, exact chunk, verbatim text, and source offsets."""
    if str(citation.get("nct_id", "")).upper() != nct_id.upper():
        return False, "nct_id_mismatch"
    if str(citation.get("protocol_version_id", "")) != str(protocol_version_id):
        return False, "protocol_version_id_mismatch"
    chunk_id_raw = citation.get("chunk_id")
    if chunk_id_raw is None:
        return False, "missing_chunk_id"
    try:
        chunk_uuid = UUID(str(chunk_id_raw))
    except ValueError:
        return False, "invalid_chunk_uuid"

    chunk_entry = chunk_lookup.get(chunk_uuid)
    if chunk_entry is None:
        return False, "chunk_not_found_in_protocol_version"

    if isinstance(chunk_entry, str):
        chunk_text = chunk_entry
        chunk_section = str(citation.get("chunk_section_type") or "CRITERION").upper()
        chunk_pv_id: UUID | None = None
        chunk_base_start: int | None = None
        chunk_base_end: int | None = None
    else:
        chunk_text = str(getattr(chunk_entry, "text", ""))
        chunk_section = str(getattr(chunk_entry, "section_type", "CRITERION")).upper()
        chunk_pv_id = getattr(chunk_entry, "protocol_version_id", None)
        chunk_base_start = getattr(chunk_entry, "char_start", None)
        chunk_base_end = getattr(chunk_entry, "char_end", None)

    if chunk_pv_id is not None and str(chunk_pv_id) != str(protocol_version_id):
        return False, "chunk_belongs_to_different_protocol_version"

    quoted = str(citation.get("quoted_text", ""))
    if not quoted.strip():
        return False, "empty_quoted_text"

    # Resolve chunk-relative offsets if supplied or required
    c_start = citation.get("chunk_char_start")
    c_end = citation.get("chunk_char_end")
    # Support legacy char_start/char_end keys if supplied explicitly
    s_start = citation.get("source_char_start", citation.get("char_start"))
    s_end = citation.get("source_char_end", citation.get("char_end"))

    if require_offsets and (c_start is None or c_end is None):
        return False, "missing_chunk_offsets"

    if c_start is not None or c_end is not None:
        if not isinstance(c_start, int) or not isinstance(c_end, int):
            return False, "non_integer_chunk_offsets"
        if c_start < 0 or c_end <= c_start or c_end > len(chunk_text):
            return False, "chunk_offsets_out_of_bounds"
        if chunk_text[c_start:c_end] != quoted:
            return False, "chunk_slice_mismatch"
    else:
        # Even without offsets, quoted text MUST exist inside the exact cited chunk (never fall back to other chunks)
        if quoted not in chunk_text:
            return False, "quote_not_found_in_cited_chunk"

    # For eligibility sections, verify exact source offsets against raw_eligibility_text
    is_elig_section = chunk_section in {"CRITERION", "INCLUSION", "EXCLUSION"}
    if is_elig_section:
        if require_offsets and (s_start is None or s_end is None):
            return False, "missing_source_offsets"
        if s_start is not None or s_end is not None:
            if not isinstance(s_start, int) or not isinstance(s_end, int):
                return False, "non_integer_source_offsets"
            if s_start < 0 or s_end <= s_start or s_end > len(raw_eligibility_text):
                return False, "source_offsets_out_of_bounds"
            if raw_eligibility_text[s_start:s_end] != quoted:
                return False, "source_slice_mismatch"
            if chunk_base_start is not None and c_start is not None and s_start != chunk_base_start + c_start:
                return False, "chunk_to_source_start_mismatch"
            if chunk_base_start is not None and c_end is not None and s_end != chunk_base_start + c_end:
                return False, "chunk_to_source_end_mismatch"
            if chunk_base_end is not None and s_end > chunk_base_end:
                return False, "source_end_exceeds_chunk_end"
    elif s_start is not None or s_end is not None:
        # For SUMMARY chunk citations, validate offset range inside chunk_text
        if not isinstance(s_start, int) or not isinstance(s_end, int):
            return False, "non_integer_summary_offsets"
        if s_start < 0 or s_end <= s_start or s_end > len(chunk_text):
            return False, "summary_offsets_out_of_bounds"
        if chunk_text[s_start:s_end] != quoted:
            return False, "summary_slice_mismatch"

    return True, None


def verify_citation_against_source(
    *,
    citation: dict[str, Any],
    nct_id: str,
    protocol_version_id: UUID,
    chunk_lookup: dict[UUID, Any],
    raw_eligibility_text: str,
    require_offsets: bool = False,
) -> bool:
    """Strictly verify that a citation matches stored protocol version, exact chunk, and source offsets."""
    ok, _ = verify_citation_detailed(
        citation=citation,
        nct_id=nct_id,
        protocol_version_id=protocol_version_id,
        chunk_lookup=chunk_lookup,
        raw_eligibility_text=raw_eligibility_text,
        require_offsets=require_offsets,
    )
    return ok


def _check_protocol_parse_completeness(
    raw_eligibility_text: str,
    criteria_rows: Sequence[Any],
) -> list[str]:
    """Detect empty criteria sets or incomplete protocol eligibility parsing."""
    reasons: list[str] = []
    stripped = (raw_eligibility_text or "").strip()
    if len(criteria_rows) == 0:
        reasons.append("EMPTY_CRITERIA_SET")
        if stripped:
            reasons.append("INCOMPLETE_PROTOCOL_PARSING")
        return reasons

    inclusion_rows = [c for c in criteria_rows if str(c.polarity).upper() == "INCLUSION"]
    exclusion_rows = [c for c in criteria_rows if str(c.polarity).upper() == "EXCLUSION"]

    inc_m = re.search(r"(?:key\s+)?inclusion\s+criteria\s*:?", stripped, re.I)
    exc_m = re.search(r"(?:key\s+)?exclusion\s+criteria\s*:?", stripped, re.I)

    if inc_m and len(inclusion_rows) == 0:
        # Verify whether substantive non-heading text follows the inclusion heading
        inc_end = exc_m.start() if (exc_m and exc_m.start() > inc_m.end()) else len(stripped)
        if len(stripped[inc_m.end() : inc_end].strip()) >= 8:
            reasons.append("INCOMPLETE_INCLUSION_PARSING")

    if exc_m and len(exclusion_rows) == 0:
        exc_end = inc_m.start() if (inc_m and inc_m.start() > exc_m.end()) else len(stripped)
        if len(stripped[exc_m.end() : exc_end].strip()) >= 8:
            reasons.append("INCOMPLETE_EXCLUSION_PARSING")

    # Coverage ratio guard: ensure parsed criteria capture a reasonable fraction of substantive raw text
    if len(stripped) >= 40:
        heading_stripped = re.sub(r"(?i)(?:key\s+)?(?:inclusion|exclusion)\s+criteria\s*:?", "", stripped)
        non_ws_raw = len(re.sub(r"\s+", "", heading_stripped))
        non_ws_parsed = sum(len(re.sub(r"\s+", "", str(getattr(c, "raw_text", "")))) for c in criteria_rows)
        if non_ws_raw >= 30 and (non_ws_parsed / max(1, non_ws_raw)) < 0.25:
            reasons.append("INCOMPLETE_PROTOCOL_PARSING")

    return reasons


def screen_patient_against_protocol(
    *,
    normalized_patient: dict[str, Any],
    nct_id: str,
    protocol_version_id: UUID,
    raw_eligibility_text: str,
    sex_constraint: str,
    min_age_years: float | None,
    max_age_years: float | None,
    criteria_rows: Sequence[Any],
    chunks_rows: Sequence[Any],
) -> ProtocolScreeningResult:
    """Deterministically screen one normalized patient against a pinned protocol version."""
    chunk_records: dict[UUID, Any] = {c.id: c for c in chunks_rows}
    summary_chunk = next((c for c in chunks_rows if c.section_type == "SUMMARY"), chunks_rows[0] if chunks_rows else None)
    summary_chunk_id = summary_chunk.id if summary_chunk is not None else None

    eval_results: list[CriterionEvalResult] = []
    missing_checklist: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []

    matched_inclusion = 0
    matched_parsed_inclusion = 0
    failed_inclusion = 0
    verified_failed_inclusion = 0
    triggered_exclusion = 0
    verified_triggered_exclusion = 0
    unknown_count = 0
    unsupported_count = 0
    has_consent_pending = False

    def _build_summary_citation(polarity: str) -> tuple[dict[str, Any], bool, str | None, int | None, int | None]:
        if summary_chunk is None:
            return {}, False, "missing_summary_chunk", None, None
        s_text = str(summary_chunk.text)
        marker = "Structured Eligibility Limits:"
        m_pos = s_text.find(marker)
        if m_pos >= 0:
            line_end = s_text.find("\n", m_pos)
            c_start = m_pos
            c_end = line_end if line_end > m_pos else len(s_text)
        else:
            c_start = 0
            c_end = min(len(s_text), 180)
        quote = s_text[c_start:c_end]
        cit_obj = {
            "nct_id": nct_id,
            "protocol_version_id": str(protocol_version_id),
            "chunk_id": str(summary_chunk.id),
            "chunk_section_type": str(summary_chunk.section_type),
            "polarity": polarity,
            "quoted_text": quote,
            "chunk_char_start": c_start,
            "chunk_char_end": c_end,
            "source_char_start": c_start,
            "source_char_end": c_end,
        }
        ok, err = verify_citation_detailed(
            citation=cit_obj,
            nct_id=nct_id,
            protocol_version_id=protocol_version_id,
            chunk_lookup=chunk_records,
            raw_eligibility_text=raw_eligibility_text,
            require_offsets=True,
        )
        return cit_obj, ok, err, c_start, c_end

    # 1) Structured ClinicalTrials.gov age & sex header check
    if min_age_years is not None or max_age_years is not None:
        age = normalized_patient.get("age_years")
        age_ok = True
        if min_age_years is not None and (age is None or float(age) < float(min_age_years)):
            age_ok = False
        if max_age_years is not None and (age is None or float(age) > float(max_age_years)):
            age_ok = False
        age_status = "UNKNOWN" if age is None else ("MET" if age_ok else "NOT_MET")
        cit_obj, cit_ok, cit_err, c_start, c_end = _build_summary_citation("INCLUSION")
        if age_status == "MET":
            matched_inclusion += 1
        elif age_status == "NOT_MET":
            failed_inclusion += 1
            if cit_ok:
                verified_failed_inclusion += 1
        else:
            unknown_count += 1
            missing_checklist.append(
                {"item": "age_years", "kind": "demographics", "required": f"Age in [{min_age_years}, {max_age_years}]", "reason": "Undocumented age"}
            )
        if cit_ok:
            citations.append(cit_obj)
        eval_results.append(
            CriterionEvalResult(
                criterion_id=None,
                polarity="INCLUSION",
                raw_text=f"Structured Protocol Age Range: min={min_age_years}, max={max_age_years} years",
                rule_summary=f"Age >= {min_age_years or 0} and <= {max_age_years or 'unlimited'} years",
                status=age_status,
                patient_evidence={"age_years": age, "min_age": min_age_years, "max_age": max_age_years},
                citation_chunk_id=summary_chunk_id,
                citation_verified=cit_ok,
                reason=f"Patient age {age} vs structured limits [{min_age_years}, {max_age_years}].",
                citation_protocol_version_id=protocol_version_id,
                citation_char_start=c_start,
                citation_char_end=c_end,
                citation_verification_error=cit_err,
            )
        )

    if sex_constraint and sex_constraint.upper() != "ALL":
        p_sex = str(normalized_patient.get("sex", "UNKNOWN")).upper()
        cit_obj, cit_ok, cit_err, c_start, c_end = _build_summary_citation("INCLUSION")
        if p_sex == "UNKNOWN":
            s_status = "UNKNOWN"
            unknown_count += 1
            missing_checklist.append(
                {"item": "sex", "kind": "demographics", "required": f"Sex == {sex_constraint}", "reason": "Undocumented sex"}
            )
        elif p_sex == sex_constraint.upper():
            s_status = "MET"
            matched_inclusion += 1
        else:
            s_status = "NOT_MET"
            failed_inclusion += 1
            if cit_ok:
                verified_failed_inclusion += 1
        if cit_ok:
            citations.append(cit_obj)
        eval_results.append(
            CriterionEvalResult(
                criterion_id=None,
                polarity="INCLUSION",
                raw_text=f"Structured Protocol Sex Eligibility: {sex_constraint}",
                rule_summary=f"Sex == {sex_constraint}",
                status=s_status,
                patient_evidence={"sex": p_sex, "required": sex_constraint},
                citation_chunk_id=summary_chunk_id,
                citation_verified=cit_ok,
                reason=f"Patient sex '{p_sex}' vs protocol requirement '{sex_constraint}'.",
                citation_protocol_version_id=protocol_version_id,
                citation_char_start=c_start,
                citation_char_end=c_end,
                citation_verification_error=cit_err,
            )
        )

    # 2) Criterion-by-criterion AST evaluation with strict chunk + version + char offset verification
    for crit in criteria_rows:
        truth, ev, reason, missing = evaluate_ast(crit.rule_ast, normalized_patient)
        polarity = str(crit.polarity).upper()

        chunk_id = crit.chunk_id or summary_chunk_id
        chunk_obj = chunk_records.get(chunk_id) if chunk_id else None
        chunk_text = str(getattr(chunk_obj, "text", "")) if chunk_obj is not None else ""
        chunk_section = str(getattr(chunk_obj, "section_type", "CRITERION")).upper() if chunk_obj is not None else "CRITERION"

        quoted = str(crit.raw_text)
        c_pos = chunk_text.find(quoted) if chunk_text and quoted else -1
        c_start_val: int | None = c_pos if c_pos >= 0 else None
        c_end_val: int | None = (c_pos + len(quoted)) if c_pos >= 0 else None

        crit_char_start = getattr(crit, "char_start", None)
        crit_char_end = getattr(crit, "char_end", None)
        if isinstance(crit_char_start, int) and isinstance(crit_char_end, int) and crit_char_end > crit_char_start:
            s_start_val: int | None = crit_char_start
            s_end_val: int | None = crit_char_end
        elif chunk_obj is not None and getattr(chunk_obj, "char_start", None) is None:
            # Lightweight in-memory unit-test mock without stored char offsets: resolve exact verbatim slice
            r_pos = raw_eligibility_text.find(quoted) if quoted else -1
            s_start_val = r_pos if r_pos >= 0 else None
            s_end_val = (r_pos + len(quoted)) if r_pos >= 0 else None
        else:
            s_start_val = None
            s_end_val = None

        cit_obj = {
            "nct_id": nct_id,
            "protocol_version_id": str(protocol_version_id),
            "chunk_id": str(chunk_id) if chunk_id else None,
            "chunk_section_type": chunk_section,
            "polarity": polarity,
            "quoted_text": quoted,
            "chunk_char_start": c_start_val,
            "chunk_char_end": c_end_val,
            "source_char_start": s_start_val,
            "source_char_end": s_end_val,
        }
        cit_ok, cit_err = verify_citation_detailed(
            citation=cit_obj,
            nct_id=nct_id,
            protocol_version_id=protocol_version_id,
            chunk_lookup=chunk_records,
            raw_eligibility_text=raw_eligibility_text,
            require_offsets=True,
        )
        if cit_ok:
            citations.append(cit_obj)

        if truth == "PROCEDURAL_CONSENT":
            status = "NEEDS_CONSENT_VERIFICATION"
            has_consent_pending = True
            missing_checklist.extend(missing)
        elif truth == "UNSUPPORTED":
            status = "UNSUPPORTED"
            unsupported_count += 1
            missing_checklist.extend(missing)
        elif polarity == "INCLUSION":
            if truth == "TRUE":
                status = "MET"
                matched_inclusion += 1
                if cit_ok:
                    matched_parsed_inclusion += 1
            elif truth == "FALSE":
                status = "NOT_MET"
                failed_inclusion += 1
                if cit_ok:
                    verified_failed_inclusion += 1
            else:
                status = "UNKNOWN"
                unknown_count += 1
                missing_checklist.extend(missing)
        else:  # EXCLUSION
            if truth == "TRUE":
                status = "NOT_MET"
                triggered_exclusion += 1
                if cit_ok:
                    verified_triggered_exclusion += 1
            elif truth == "FALSE":
                status = "MET"
            else:
                status = "UNKNOWN"
                unknown_count += 1
                missing_checklist.extend(missing)

        eval_results.append(
            CriterionEvalResult(
                criterion_id=crit.id,
                polarity=polarity,
                raw_text=quoted,
                rule_summary=f"{crit.rule_ast.get('type', 'RULE')} ({polarity})",
                status=status,
                patient_evidence=ev,
                citation_chunk_id=chunk_id,
                citation_verified=cit_ok,
                reason=reason,
                missing_items=missing,
                citation_protocol_version_id=protocol_version_id,
                citation_char_start=s_start_val,
                citation_char_end=s_end_val,
                citation_verification_error=cit_err,
            )
        )

    # Check parse completeness and supporting evidence invariants (Finding #2)
    parse_incomplete_reasons = _check_protocol_parse_completeness(raw_eligibility_text, criteria_rows)
    if parse_incomplete_reasons:
        missing_checklist.append(
            {
                "item": "protocol_eligibility_parsing",
                "kind": "protocol_integrity",
                "required": "Complete parsed inclusion and exclusion criteria verified against protocol source",
                "reason": "; ".join(parse_incomplete_reasons),
            }
        )

    all_citations_ok = bool(eval_results) and all(r.citation_verified for r in eval_results)
    if not all_citations_ok:
        metrics_registry.record_error("citation_verification_failed")
        missing_checklist.append(
            {
                "item": "citation_verification",
                "kind": "evidence_integrity",
                "required": "Exact source chunk, protocol version, and character offset citation verification",
                "reason": "One or more criterion citations failed strict source verification",
            }
        )

    has_verified_supporting_evidence = (
        len(criteria_rows) > 0
        and matched_parsed_inclusion >= 1
        and len(citations) >= 1
        and all_citations_ok
    )
    if (
        not has_verified_supporting_evidence
        and not (verified_failed_inclusion > 0 or verified_triggered_exclusion > 0)
        and matched_parsed_inclusion == 0
    ):
        missing_checklist.append(
            {
                "item": "supporting_inclusion_evidence",
                "kind": "clinical_evidence",
                "required": "At least one verified clinical inclusion criterion matched with source citation",
                "reason": "No verified clinical inclusion evidence supports POTENTIALLY_ELIGIBLE classification",
            }
        )

    # Deduplicate missing checklist items
    dedup_missing: list[dict[str, Any]] = []
    seen_items: set[str] = set()
    for m in missing_checklist:
        key = f"{m.get('item')}::{m.get('kind')}"
        if key not in seen_items:
            seen_items.add(key)
            dedup_missing.append(m)

    review_reasons: list[str] = []
    if verified_failed_inclusion > 0 or verified_triggered_exclusion > 0:
        outcome = "INELIGIBLE"
        if unsupported_count > 0:
            review_reasons.append("UNSUPPORTED_CRITERIA_PRESENT")
        if parse_incomplete_reasons:
            review_reasons.extend(parse_incomplete_reasons)
        if not all_citations_ok:
            review_reasons.append("CITATION_VERIFICATION_FAILED")
        requires_human_review = bool(review_reasons)
    elif (
        len(criteria_rows) == 0
        or bool(parse_incomplete_reasons)
        or unknown_count > 0
        or unsupported_count > 0
        or not all_citations_ok
        or not has_verified_supporting_evidence
    ):
        outcome = "INSUFFICIENT_EVIDENCE"
        requires_human_review = True
        for pr in parse_incomplete_reasons:
            if pr not in review_reasons:
                review_reasons.append(pr)
        if unknown_count > 0:
            review_reasons.append("MISSING_PATIENT_DATA")
        if unsupported_count > 0:
            review_reasons.append("UNSUPPORTED_CRITERIA")
        if not all_citations_ok:
            review_reasons.append("CITATION_VERIFICATION_FAILED")
        if matched_parsed_inclusion == 0 and "EMPTY_CRITERIA_SET" not in review_reasons:
            review_reasons.append("MISSING_SUPPORTING_EVIDENCE")
    else:
        outcome = "POTENTIALLY_ELIGIBLE"
        requires_human_review = True
        review_reasons.append("CLINICAL_OUTREACH_APPROVAL_REQUIRED")
        if has_consent_pending:
            review_reasons.append("INFORMED_CONSENT_VERIFICATION")

    return ProtocolScreeningResult(
        outcome=outcome,
        matched_inclusion_count=matched_inclusion,
        failed_inclusion_count=failed_inclusion,
        triggered_exclusion_count=triggered_exclusion,
        unknown_count=unknown_count,
        unsupported_count=unsupported_count,
        requires_human_review=requires_human_review,
        review_reasons=review_reasons,
        missing_checklist=dedup_missing,
        citations=citations[:25],
        citation_verified=all_citations_ok,
        criterion_results=eval_results,
    )
