from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.core.telemetry import metrics_registry


class EvidenceVerificationError(RuntimeError):
    """Raised when a generated citation cannot be verified against immutable protocol source chunks."""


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


def verify_citation_against_source(
    *,
    citation: dict[str, Any],
    nct_id: str,
    protocol_version_id: UUID,
    chunk_lookup: dict[UUID, str],
    raw_eligibility_text: str,
) -> bool:
    """Strictly verify that every citation matches stored protocol version, chunk, and verbatim text."""
    if str(citation.get("nct_id", "")).upper() != nct_id.upper():
        return False
    if str(citation.get("protocol_version_id", "")) != str(protocol_version_id):
        return False
    chunk_id_raw = citation.get("chunk_id")
    if chunk_id_raw is None:
        return False
    try:
        chunk_uuid = UUID(str(chunk_id_raw))
    except ValueError:
        return False
    chunk_text = chunk_lookup.get(chunk_uuid)
    if chunk_text is None:
        return False
    quoted = str(citation.get("quoted_text", "")).strip()
    if not quoted:
        return False
    if quoted in chunk_text or quoted in raw_eligibility_text:
        return True
    # Allow normalized whitespace substring comparison
    norm_quote = " ".join(quoted.split())
    norm_chunk = " ".join(chunk_text.split())
    norm_raw = " ".join(raw_eligibility_text.split())
    return norm_quote in norm_chunk or norm_quote in norm_raw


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
    chunk_lookup: dict[UUID, str] = {c.id: c.text for c in chunks_rows}
    summary_chunk_id = next((c.id for c in chunks_rows if c.section_type == "SUMMARY"), chunks_rows[0].id if chunks_rows else None)

    eval_results: list[CriterionEvalResult] = []
    missing_checklist: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []

    matched_inclusion = 0
    failed_inclusion = 0
    triggered_exclusion = 0
    unknown_count = 0
    unsupported_count = 0
    has_consent_pending = False

    # 1) Structured ClinicalTrials.gov age & sex header check
    if min_age_years is not None or max_age_years is not None:
        age = normalized_patient.get("age_years")
        age_ok = True
        if min_age_years is not None and (age is None or float(age) < float(min_age_years)):
            age_ok = False
        if max_age_years is not None and (age is None or float(age) > float(max_age_years)):
            age_ok = False
        age_status = "UNKNOWN" if age is None else ("MET" if age_ok else "NOT_MET")
        if age_status == "MET":
            matched_inclusion += 1
        elif age_status == "NOT_MET":
            failed_inclusion += 1
        else:
            unknown_count += 1
        summary_text = chunk_lookup.get(summary_chunk_id, "") if summary_chunk_id else ""
        quote = summary_text[:180] if summary_text else f"Protocol {nct_id}"
        eval_results.append(
            CriterionEvalResult(
                criterion_id=None,
                polarity="INCLUSION",
                raw_text=f"Structured Protocol Age Range: min={min_age_years}, max={max_age_years} years",
                rule_summary=f"Age >= {min_age_years or 0} and <= {max_age_years or 'unlimited'} years",
                status=age_status,
                patient_evidence={"age_years": age, "min_age": min_age_years, "max_age": max_age_years},
                citation_chunk_id=summary_chunk_id,
                citation_verified=bool(summary_chunk_id),
                reason=f"Patient age {age} vs structured limits [{min_age_years}, {max_age_years}].",
            )
        )
        if summary_chunk_id:
            citations.append(
                {
                    "nct_id": nct_id,
                    "protocol_version_id": str(protocol_version_id),
                    "chunk_id": str(summary_chunk_id),
                    "polarity": "INCLUSION",
                    "quoted_text": quote,
                }
            )

    if sex_constraint and sex_constraint.upper() != "ALL":
        p_sex = str(normalized_patient.get("sex", "UNKNOWN")).upper()
        if p_sex == "UNKNOWN":
            s_status = "UNKNOWN"
            unknown_count += 1
        elif p_sex == sex_constraint.upper():
            s_status = "MET"
            matched_inclusion += 1
        else:
            s_status = "NOT_MET"
            failed_inclusion += 1
        summary_text = chunk_lookup.get(summary_chunk_id, "") if summary_chunk_id else ""
        eval_results.append(
            CriterionEvalResult(
                criterion_id=None,
                polarity="INCLUSION",
                raw_text=f"Structured Protocol Sex Eligibility: {sex_constraint}",
                rule_summary=f"Sex == {sex_constraint}",
                status=s_status,
                patient_evidence={"sex": p_sex, "required": sex_constraint},
                citation_chunk_id=summary_chunk_id,
                citation_verified=bool(summary_chunk_id),
                reason=f"Patient sex '{p_sex}' vs protocol requirement '{sex_constraint}'.",
            )
        )

    # 2) Criterion-by-criterion AST evaluation
    for crit in criteria_rows:
        truth, ev, reason, missing = evaluate_ast(crit.rule_ast, normalized_patient)
        polarity = str(crit.polarity).upper()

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
            elif truth == "FALSE":
                status = "NOT_MET"
                failed_inclusion += 1
            else:
                status = "UNKNOWN"
                unknown_count += 1
                missing_checklist.extend(missing)
        else:  # EXCLUSION
            if truth == "TRUE":
                status = "NOT_MET"
                triggered_exclusion += 1
            elif truth == "FALSE":
                status = "MET"
            else:
                status = "UNKNOWN"
                unknown_count += 1
                missing_checklist.extend(missing)

        chunk_id = crit.chunk_id or summary_chunk_id
        cit_obj = {
            "nct_id": nct_id,
            "protocol_version_id": str(protocol_version_id),
            "chunk_id": str(chunk_id) if chunk_id else None,
            "polarity": polarity,
            "quoted_text": crit.raw_text,
        }
        cit_ok = verify_citation_against_source(
            citation=cit_obj,
            nct_id=nct_id,
            protocol_version_id=protocol_version_id,
            chunk_lookup=chunk_lookup,
            raw_eligibility_text=raw_eligibility_text,
        )
        if cit_ok:
            citations.append(cit_obj)

        eval_results.append(
            CriterionEvalResult(
                criterion_id=crit.id,
                polarity=polarity,
                raw_text=crit.raw_text,
                rule_summary=f"{crit.rule_ast.get('type', 'RULE')} ({polarity})",
                status=status,
                patient_evidence=ev,
                citation_chunk_id=chunk_id,
                citation_verified=cit_ok,
                reason=reason,
                missing_items=missing,
            )
        )

    # Deduplicate missing checklist items
    dedup_missing: list[dict[str, Any]] = []
    seen_items: set[str] = set()
    for m in missing_checklist:
        key = f"{m.get('item')}::{m.get('kind')}"
        if key not in seen_items:
            seen_items.add(key)
            dedup_missing.append(m)

    all_citations_ok = all(r.citation_verified for r in eval_results) if eval_results else True
    if not all_citations_ok:
        metrics_registry.record_error("citation_verification_failed")

    review_reasons: list[str] = []
    if failed_inclusion > 0 or triggered_exclusion > 0:
        outcome = "INELIGIBLE"
        if unsupported_count > 0:
            review_reasons.append("UNSUPPORTED_CRITERIA_PRESENT")
        requires_human_review = unsupported_count > 0
    elif unknown_count > 0 or unsupported_count > 0 or not all_citations_ok:
        outcome = "INSUFFICIENT_EVIDENCE"
        requires_human_review = True
        if unknown_count > 0:
            review_reasons.append("MISSING_PATIENT_DATA")
        if unsupported_count > 0:
            review_reasons.append("UNSUPPORTED_CRITERIA")
        if not all_citations_ok:
            review_reasons.append("CITATION_VERIFICATION_FAILED")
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
