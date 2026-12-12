from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.security import sanitize_untrusted_text

CT_GOV_BASE_URL = "https://clinicaltrials.gov/api/v2/studies"


class ClinicalTrialsClient:
    """HTTP client for ClinicalTrials.gov API v2 with retries and deterministic metadata extraction."""

    def __init__(self, timeout_seconds: float = 20.0) -> None:
        self.timeout_seconds = timeout_seconds

    def fetch_study(self, nct_id: str) -> dict[str, Any]:
        clean_nct = nct_id.strip().upper()
        url = f"{CT_GOV_BASE_URL}/{clean_nct}"
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.get(url, params={"format": "json"})
            resp.raise_for_status()
            return resp.json()

    def search_studies(
        self,
        *,
        query_cond: str | None = None,
        query_term: str | None = None,
        status_filter: list[str] | None = None,
        page_size: int = 50,
        max_studies: int = 50,
    ) -> list[dict[str, Any]]:
        studies: list[dict[str, Any]] = []
        next_token: str | None = None

        with httpx.Client(timeout=self.timeout_seconds) as client:
            while len(studies) < max_studies:
                params: dict[str, Any] = {
                    "format": "json",
                    "pageSize": min(page_size, max_studies - len(studies)),
                }
                if query_cond:
                    params["query.cond"] = query_cond
                if query_term:
                    params["query.term"] = query_term
                if status_filter:
                    params["filter.overallStatus"] = ",".join(status_filter)
                if next_token:
                    params["pageToken"] = next_token

                last_exc: Exception | None = None
                for attempt in range(3):
                    try:
                        resp = client.get(CT_GOV_BASE_URL, params=params)
                        resp.raise_for_status()
                        payload = resp.json()
                        break
                    except Exception as exc:
                        last_exc = exc
                        time.sleep(0.5 * (2**attempt))
                else:
                    raise RuntimeError(f"ClinicalTrials.gov API v2 fetch failed: {last_exc}")

                batch = payload.get("studies", [])
                if not batch:
                    break
                studies.extend(batch)
                next_token = payload.get("nextPageToken")
                if not next_token:
                    break

        return studies[:max_studies]


def parse_age_string_to_years(age_str: str | None) -> float | None:
    if not age_str:
        return None
    parts = age_str.strip().split()
    if not parts:
        return None
    try:
        value = float(parts[0])
    except ValueError:
        return None
    unit = parts[1].lower() if len(parts) > 1 else "years"
    if unit.startswith("year"):
        return value
    if unit.startswith("month"):
        return round(value / 12.0, 4)
    if unit.startswith("week"):
        return round(value / 52.1429, 4)
    if unit.startswith("day"):
        return round(value / 365.25, 4)
    return value


def extract_protocol_metadata(raw_study: dict[str, Any]) -> dict[str, Any]:
    """Extract normalized, sanitized metadata and content checksum from raw CT.gov study JSON."""
    ps = raw_study.get("protocolSection", {})
    ident = ps.get("identificationModule", {})
    status_mod = ps.get("statusModule", {})
    sponsor_mod = ps.get("sponsorCollaboratorsModule", {})
    desc_mod = ps.get("descriptionModule", {})
    cond_mod = ps.get("conditionsModule", {})
    design_mod = ps.get("designModule", {})
    arms_mod = ps.get("armsInterventionsModule", {})
    elig_mod = ps.get("eligibilityModule", {})

    nct_id = sanitize_untrusted_text(ident.get("nctId", ""), max_len=32).upper()
    brief_title = sanitize_untrusted_text(ident.get("briefTitle", ""), max_len=1000)
    official_title = sanitize_untrusted_text(ident.get("officialTitle", ""), max_len=2000) or None
    brief_summary = sanitize_untrusted_text(desc_mod.get("briefSummary", ""), max_len=8000) or None
    overall_status = sanitize_untrusted_text(status_mod.get("overallStatus", ""), max_len=64) or "UNKNOWN"
    last_update_post_date = (
        sanitize_untrusted_text((status_mod.get("lastUpdatePostDateStruct") or {}).get("date", ""), max_len=32) or None
    )
    study_type = sanitize_untrusted_text(design_mod.get("studyType", ""), max_len=64) or None
    phases = [sanitize_untrusted_text(p, max_len=32) for p in (design_mod.get("phases") or []) if p]
    phase = ", ".join(phases) if phases else None
    sponsor = sanitize_untrusted_text((sponsor_mod.get("leadSponsor") or {}).get("name", ""), max_len=500) or None

    conditions = [sanitize_untrusted_text(c, max_len=256) for c in (cond_mod.get("conditions") or []) if c]
    interventions = [
        sanitize_untrusted_text(f"{item.get('type', '')}: {item.get('name', '')}".strip(": "), max_len=256)
        for item in (arms_mod.get("interventions") or [])
        if item.get("name")
    ]

    raw_eligibility_text = sanitize_untrusted_text(elig_mod.get("eligibilityCriteria", ""), max_len=30000)
    sex = sanitize_untrusted_text(elig_mod.get("sex", "ALL"), max_len=32).upper() or "ALL"
    min_age = parse_age_string_to_years(elig_mod.get("minimumAge"))
    max_age = parse_age_string_to_years(elig_mod.get("maximumAge"))
    healthy_volunteers = elig_mod.get("healthyVolunteers")
    if not isinstance(healthy_volunteers, bool):
        healthy_volunteers = None

    canonical_for_hash = json.dumps(
        {
            "nct_id": nct_id,
            "title": brief_title,
            "status": overall_status,
            "last_update_post_date": last_update_post_date,
            "eligibility": raw_eligibility_text,
            "sex": sex,
            "min_age": min_age,
            "max_age": max_age,
            "conditions": conditions,
        },
        sort_keys=True,
    )
    content_hash = hashlib.sha256(canonical_for_hash.encode("utf-8")).hexdigest()

    return {
        "nct_id": nct_id,
        "title": brief_title or nct_id,
        "official_title": official_title,
        "brief_summary": brief_summary,
        "phase": phase,
        "status": overall_status,
        "study_type": study_type,
        "sponsor": sponsor,
        "conditions": conditions,
        "interventions": interventions,
        "last_update_post_date": last_update_post_date,
        "retrieved_at": datetime.now(UTC),
        "raw_eligibility_text": raw_eligibility_text,
        "sex": sex,
        "minimum_age_years": min_age,
        "maximum_age_years": max_age,
        "healthy_volunteers": healthy_volunteers,
        "content_hash": content_hash,
    }
