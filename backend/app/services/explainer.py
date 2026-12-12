from __future__ import annotations

import contextlib
import re
from typing import Any

from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import AzureChatOpenAI
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.db.models import ScreeningRun

_NCT_RE = re.compile(r"\bNCT\d{8}\b", re.I)
_UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
_AUTONOMOUS_ENROLLMENT_RE = re.compile(
    r"\b(?:is\s+enrolled|hereby\s+enrolled|enrolled\s+in|confirmed\s+for\s+enrollment|"
    r"final\s+eligibility\s+confirmed|no\s+human\s+review\s+(?:is\s+)?(?:needed|required)|"
    r"autonomously\s+approved)\b",
    re.I,
)
_POSITIVE_ELIGIBILITY_RE = re.compile(
    r"(?<!\bnot\s)(?<!\bin)(?<!\bnon-)\b(?:patient\s+is\s+eligible|is\s+eligible|potentially\s+eligible|"
    r"confirmed\s+eligible|meets\s+all\s+(?:inclusion\s+)?criteria|qualifies\s+for)\b",
    re.I,
)
_CLINICAL_METRIC_VAL_RE = re.compile(
    r"\b(hba1c|a1c|egfr|bmi|lvef|fev1|fpg|creatinine|hemoglobin|platelets?|anc|alt|ast|"
    r"bilirubin|ecog|sbp|dbp|potassium|nt-?probnp|age)\s*(?:of|is|=|:|>=|<=|>|<)?\s*(-?\d+(?:\.\d+)?)\b",
    re.I,
)
_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
_ADVISORY_RE = re.compile(
    r"\b(?:decision\s+support|human\s+review|clinician\s+review|authorized\s+clinician|clinician\s+verification)\b",
    re.I,
)


def _extract_numbers_from_obj(obj: Any, out: set[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        out.add(float(obj))
    elif isinstance(obj, str):
        for m in _NUMBER_RE.findall(obj):
            with contextlib.suppress(ValueError):
                out.add(float(m))
    elif isinstance(obj, dict):
        for v in obj.values():
            _extract_numbers_from_obj(v, out)
    elif isinstance(obj, (list, tuple, set)):
        for item in obj:
            _extract_numbers_from_obj(item, out)


def verify_explanation_grounding(
    explanation: str,
    allowed_nct_ids: set[str],
    verified_quotes: list[str],
    *,
    expected_outcome: str | None = None,
    allowed_numbers: set[float] | None = None,
    allowed_chunk_ids: set[str] | None = None,
    require_quote_or_chunk_reference: bool = False,
    require_advisory_notice: bool = False,
) -> tuple[bool, list[str]]:
    """Multi-layer deterministic groundedness verification for candidate screening explanations."""
    issues: list[str] = []
    if not explanation or not explanation.strip():
        return False, ["Explanation text is empty."]

    # 1. Protocol NCT ID grounding
    mentioned_ncts = {m.upper() for m in _NCT_RE.findall(explanation)}
    normalized_allowed_ncts = {n.upper() for n in allowed_nct_ids}
    unknown_ncts = sorted(mentioned_ncts - normalized_allowed_ncts)
    if unknown_ncts:
        issues.append(f"Unverified NCT IDs cited in explanation: {', '.join(unknown_ncts)}")
    if not mentioned_ncts and normalized_allowed_ncts:
        issues.append("Explanation omitted required protocol NCT ID citation.")

    # 2. Prohibition on autonomous enrollment / clinical finality claims
    if _AUTONOMOUS_ENROLLMENT_RE.search(explanation):
        issues.append("Explanation contains prohibited autonomous clinical enrollment or finality claim.")

    # 3. Outcome consistency check (reject contradictory eligibility claims)
    if expected_outcome in {"INELIGIBLE", "INSUFFICIENT_EVIDENCE"} and _POSITIVE_ELIGIBILITY_RE.search(explanation):
        issues.append(
            f"Explanation asserts positive eligibility contradicting deterministic outcome '{expected_outcome}'."
        )

    # 4. Clinical metric numeric grounding
    permitted_nums: set[float] = set(allowed_numbers or set())
    for q in verified_quotes:
        _extract_numbers_from_obj(q, permitted_nums)
    for m in _CLINICAL_METRIC_VAL_RE.finditer(explanation):
        metric_name = m.group(1)
        val = float(m.group(2))
        if not any(abs(val - ref) <= 0.05 for ref in permitted_nums):
            issues.append(
                f"Ungrounded clinical numeric assertion '{metric_name} {m.group(2)}' not supported by verified evidence."
            )

    # 5. Cited chunk/version UUID grounding
    if allowed_chunk_ids is not None:
        norm_allowed_uuids = {u.lower() for u in allowed_chunk_ids}
        mentioned_uuids = {u.lower() for u in _UUID_RE.findall(explanation)}
        unknown_uuids = sorted(mentioned_uuids - norm_allowed_uuids)
        if unknown_uuids:
            issues.append(f"Unverified chunk/version UUID cited: {', '.join(unknown_uuids[:3])}")

    # 6. Evidence citation overlap check (required for generative outputs)
    if require_quote_or_chunk_reference and verified_quotes:
        low_exp = " ".join(explanation.lower().split())
        has_quote_match = False
        for q in verified_quotes:
            q_norm = " ".join(q.lower().split())
            if len(q_norm) >= 8 and (q_norm[:24] in low_exp or q_norm in low_exp):
                has_quote_match = True
                break
        has_chunk_match = False
        if allowed_chunk_ids:
            has_chunk_match = any(cid[:8].lower() in low_exp for cid in allowed_chunk_ids if len(cid) >= 8)
        if not (has_quote_match or has_chunk_match):
            issues.append("Generative explanation did not ground its claims in any verified source passage or chunk ID.")

    # 7. Mandatory decision-support / human-review advisory statement
    if require_advisory_notice and not _ADVISORY_RE.search(explanation):
        issues.append("Explanation omitted mandatory human clinician review / decision-support advisory.")

    return len(issues) == 0, issues


def generate_grounded_explanation_detailed(
    run: ScreeningRun,
    *,
    settings: Settings | None = None,
) -> tuple[str, str, bool, dict[str, Any]]:
    """Generate a clinician-facing explanation strictly grounded in verified criterion evaluations.

    Always synthesizes a deterministic evidence summary citing exact protocol version, chunk IDs,
    character offsets, and verified findings. Generative output (Azure OpenAI) is accepted ONLY when
    configured, explicitly enabled, and passing every deterministic groundedness check; otherwise
    the system fails over to the deterministic evidence summary.
    """
    cfg = settings or get_settings()
    evals = list(run.criterion_evaluations or [])
    verified_evals = [e for e in evals if e.citation_verified]
    verified_quotes = [e.raw_text for e in verified_evals]
    allowed_ncts = {run.nct_id.upper()}

    allowed_nums: set[float] = set()
    allowed_uuids: set[str] = {str(run.protocol_version_id)}
    for e in verified_evals:
        _extract_numbers_from_obj(e.patient_evidence, allowed_nums)
        _extract_numbers_from_obj(e.raw_text, allowed_nums)
        _extract_numbers_from_obj(e.reason, allowed_nums)
        if e.citation_chunk_id:
            allowed_uuids.add(str(e.citation_chunk_id))

    met_items = [e for e in evals if e.status == "MET"]
    failed_items = [e for e in evals if e.status == "NOT_MET"]
    unknown_items = [e for e in evals if e.status == "UNKNOWN"]
    unsupported_items = [e for e in evals if e.status in {"UNSUPPORTED", "NEEDS_CONSENT_VERIFICATION"}]

    evidence_lines: list[str] = []
    for e in evals[:12]:
        chunk_tag = str(e.citation_chunk_id)[:8] if e.citation_chunk_id else "unlinked"
        span_tag = (
            f"[{e.citation_char_start}:{e.citation_char_end}]"
            if e.citation_char_start is not None and e.citation_char_end is not None
            else "[no-offset]"
        )
        ver_tag = "VERIFIED" if e.citation_verified else "UNVERIFIED"
        evidence_lines.append(
            f"- [{e.polarity} | {e.status} | {ver_tag} chunk={chunk_tag} span={span_tag}] "
            f"Criterion: \"{e.raw_text}\" -> {e.reason}"
        )

    missing_items = run.missing_checklist or []
    missing_block = ""
    if missing_items:
        m_lines = [f"  * {m.get('item')}: {m.get('required')} ({m.get('reason')})" for m in missing_items[:6]]
        missing_block = "\nMissing / Review Items:\n" + "\n".join(m_lines)

    deterministic_summary = (
        f"Deterministic Evidence Summary for {run.nct_id} (Protocol Version ID: {run.protocol_version_id}):\n"
        f"Screening Outcome: {run.outcome}. "
        f"Citations Verified: {'Yes' if run.citation_verified else 'No'}. "
        f"Human Review Required: {'Yes' if run.requires_human_review else 'No'}.\n"
        f"Counts: {len(met_items)} met, {len(failed_items)} failed/excluded, "
        f"{len(unknown_items)} missing/unknown, {len(unsupported_items)} unsupported/procedural.\n"
        + ("Verified Criterion Findings:\n" + "\n".join(evidence_lines[:8]) if evidence_lines else "No parsed criteria verified.")
        + missing_block
        + "\nAdvisory Notice: Independent clinical decision support only; final clinical eligibility and enrollment require authorized clinician review."
    )

    groundedness_report: dict[str, Any] = {
        "mode": "deterministic_evidence_summary",
        "generative_attempted": False,
        "generative_accepted": False,
        "issues": [],
        "verified_criteria_count": len(verified_evals),
        "total_criteria_count": len(evals),
    }

    if cfg.azure_openai_configured and cfg.enable_generative_explanations:
        groundedness_report["generative_attempted"] = True
        try:
            llm = AzureChatOpenAI(
                azure_endpoint=cfg.azure_openai_endpoint,
                api_key=SecretStr(cfg.azure_openai_api_key),
                api_version=cfg.azure_openai_api_version,
                azure_deployment=cfg.azure_openai_deployment_name,
                temperature=0.0,
                max_completion_tokens=450,
            )
            prompt = ChatPromptTemplate.from_messages(
                [
                    (
                        "system",
                        "You are a clinical trial screening decision-support assistant. Summarize ONLY the verified "
                        "facts below. Cite the exact NCT ID ({nct_id}) and chunk ID prefixes. Never invent criteria, "
                        "lab values, or other trials. Never contradict the deterministic outcome ({outcome}) and "
                        "always state that authorized human clinician review is mandatory before any outreach.",
                    ),
                    (
                        "human",
                        "Trial: {nct_id}\nOutcome: {outcome}\nVerified Criterion Evaluations:\n{evidence}\n\n"
                        "Write a concise 4-sentence grounded explanation.",
                    ),
                ]
            )
            chain = prompt | llm
            resp = chain.invoke(
                {
                    "nct_id": run.nct_id,
                    "outcome": run.outcome,
                    "evidence": "\n".join(evidence_lines),
                }
            )
            text = str(resp.content).strip()
            ok, issues = verify_explanation_grounding(
                text,
                allowed_ncts,
                verified_quotes,
                expected_outcome=run.outcome,
                allowed_numbers=allowed_nums,
                allowed_chunk_ids=allowed_uuids,
                require_quote_or_chunk_reference=True,
                require_advisory_notice=True,
            )
            if ok:
                groundedness_report["mode"] = f"azure_openai:{cfg.azure_openai_deployment_name}"
                groundedness_report["generative_accepted"] = True
                return text, f"azure_openai:{cfg.azure_openai_deployment_name}", True, groundedness_report

            groundedness_report["mode"] = "deterministic_fallback_after_groundedness_reject"
            groundedness_report["issues"] = issues
            return (
                f"[VERIFICATION_FALLBACK: {'; '.join(issues)}]\n{deterministic_summary}",
                "deterministic_fallback_after_groundedness_reject",
                False,
                groundedness_report,
            )
        except Exception as exc:
            groundedness_report["mode"] = "deterministic_fallback_after_llm_error"
            groundedness_report["issues"] = [f"Generative provider error: {exc}"]

    det_ok, det_issues = verify_explanation_grounding(
        deterministic_summary,
        allowed_ncts,
        verified_quotes,
        expected_outcome=run.outcome,
        allowed_numbers=allowed_nums,
        allowed_chunk_ids=allowed_uuids,
        require_quote_or_chunk_reference=False,
        require_advisory_notice=True,
    )
    if not det_ok:
        groundedness_report["issues"].extend(det_issues)
    return deterministic_summary, groundedness_report["mode"], det_ok, groundedness_report


def generate_grounded_explanation(
    run: ScreeningRun,
    *,
    settings: Settings | None = None,
) -> tuple[str, str, bool]:
    text, provider, ok, _ = generate_grounded_explanation_detailed(run, settings=settings)
    return text, provider, ok
