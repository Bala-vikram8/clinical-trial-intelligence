from __future__ import annotations

import re

from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import AzureChatOpenAI
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.db.models import ScreeningRun


def verify_explanation_grounding(explanation: str, allowed_nct_ids: set[str], verified_quotes: list[str]) -> tuple[bool, list[str]]:
    """Verify that an explanation cites only known NCT IDs and does not fabricate external NCT citations."""
    mentioned_ncts = set(re.findall(r"\bNCT\d{8}\b", explanation.upper()))
    unknown_ncts = sorted(mentioned_ncts - {n.upper() for n in allowed_nct_ids})
    issues: list[str] = []
    if unknown_ncts:
        issues.append(f"Unverified NCT IDs cited in explanation: {', '.join(unknown_ncts)}")
    if not mentioned_ncts and allowed_nct_ids:
        issues.append("Explanation omitted required protocol NCT ID citation.")
    return len(issues) == 0, issues


def generate_grounded_explanation(
    run: ScreeningRun,
    *,
    settings: Settings | None = None,
) -> tuple[str, str, bool]:
    """Generate a clinician-facing explanation strictly grounded in deterministic criterion evaluations.

    Uses Azure OpenAI via LangChain when configured; otherwise synthesizes a deterministic
    evidence-cited summary. Always verifies citations before returning.
    """
    cfg = settings or get_settings()
    evals = list(run.criterion_evaluations or [])
    verified_quotes = [e.raw_text for e in evals if e.citation_verified]
    allowed_ncts = {run.nct_id.upper()}

    met_items = [e for e in evals if e.status == "MET"]
    failed_items = [e for e in evals if e.status == "NOT_MET"]
    unknown_items = [e for e in evals if e.status == "UNKNOWN"]
    unsupported_items = [e for e in evals if e.status in {"UNSUPPORTED", "NEEDS_CONSENT_VERIFICATION"}]

    evidence_lines = []
    for e in evals[:12]:
        evidence_lines.append(f"- [{e.polarity} | {e.status}] Criterion: \"{e.raw_text}\" -> {e.reason}")

    deterministic_summary = (
        f"Decision Support Summary for {run.nct_id} (Protocol Version ID: {run.protocol_version_id}):\n"
        f"Screening Outcome: {run.outcome}. "
        f"Human Review Required: {'Yes' if run.requires_human_review else 'No'}.\n"
        f"Counts: {len(met_items)} met, {len(failed_items)} failed/excluded, "
        f"{len(unknown_items)} missing/unknown, {len(unsupported_items)} unsupported/procedural.\n"
        + ("Key Findings:\n" + "\n".join(evidence_lines[:8]) if evidence_lines else "No criteria parsed.")
        + "\nAdvisory Notice: Independent clinical decision support only; final clinical eligibility requires authorized clinician review."
    )

    if cfg.azure_openai_configured:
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
                        "You are a clinical trial screening assistant. Summarize ONLY the verified facts below. "
                        "Cite the exact NCT ID ({nct_id}) and never invent criteria, numbers, or other trials. "
                        "State clearly that human clinician review is mandatory before any outreach.",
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
            ok, issues = verify_explanation_grounding(text, allowed_ncts, verified_quotes)
            if ok:
                return text, f"azure_openai:{cfg.azure_openai_deployment_name}", True
            return (
                f"[VERIFICATION_FALLBACK: {'; '.join(issues)}]\n{deterministic_summary}",
                "deterministic_fallback_after_citation_reject",
                False,
            )
        except Exception:
            pass

    ok, _ = verify_explanation_grounding(deterministic_summary, allowed_ncts, verified_quotes)
    return deterministic_summary, "deterministic_grounded_template", ok
