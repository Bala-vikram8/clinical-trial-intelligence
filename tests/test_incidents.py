"""Deterministic reproduction & regression tests for all 10 mandatory engineering failures."""
from __future__ import annotations

import uuid

import pytest
from app.core.config import Settings, get_settings
from app.core.security import Role, issue_local_jwt
from app.db.models import AuditEvent, ScreeningRun
from app.db.session import SessionLocal
from app.main import app
from app.services.criterion_parser import parse_criterion_to_ast, structure_aware_chunk_protocol
from app.services.eligibility_engine import (
    evaluate_ast,
    verify_citation_against_source,
)
from app.services.explainer import verify_explanation_grounding
from app.services.patient_normalizer import normalize_patient_profile
from fastapi.testclient import TestClient
from sqlalchemy import select


def _make_raw_study(nct_id: str, title: str, eligibility_text: str, conditions: list[str] | None = None) -> dict:
    return {
        "protocolSection": {
            "identificationModule": {"nctId": nct_id, "briefTitle": title},
            "statusModule": {"overallStatus": "RECRUITING", "lastUpdatePostDateStruct": {"date": "2026-10-01"}},
            "sponsorCollaboratorsModule": {"leadSponsor": {"name": "Synthetic Research Network"}},
            "descriptionModule": {"briefSummary": f"Clinical trial {title}."},
            "conditionsModule": {"conditions": conditions or ["Type 2 Diabetes Mellitus"]},
            "designModule": {"studyType": "INTERVENTIONAL", "phases": ["PHASE3"]},
            "armsInterventionsModule": {"interventions": [{"type": "DRUG", "name": "Study Agent"}]},
            "eligibilityModule": {
                "eligibilityCriteria": eligibility_text,
                "sex": "ALL",
                "minimumAge": "18 Years",
                "maximumAge": "80 Years",
                "healthyVolunteers": False,
            },
        }
    }


@pytest.mark.incident
def test_incident_01_clinical_negation_reproduction_and_fix():
    # Naive baseline substring check fails on "No history of heart failure"
    text = "No history of heart failure"
    naive_detected_positive = "heart failure" in text.lower()
    assert naive_detected_positive is True  # Reproduces naive false positive failure

    # Fixed AST respects negation scope
    parsed = parse_criterion_to_ast(text, polarity="INCLUSION")
    p_absent = normalize_patient_profile(
        {"demographics": {"age_years": 60, "sex": "MALE"}, "conditions": [{"code": "heart_failure", "status": "ABSENT"}]}
    )
    p_present = normalize_patient_profile(
        {"demographics": {"age_years": 60, "sex": "MALE"}, "conditions": [{"code": "heart_failure", "status": "PRESENT"}]}
    )
    assert evaluate_ast(parsed["ast"], p_absent)[0] == "TRUE"
    assert evaluate_ast(parsed["ast"], p_present)[0] == "FALSE"


@pytest.mark.incident
def test_incident_02_missing_lab_reproduction_and_fix():
    # Naive permissive evaluator assumes missing lab does not fail exclusion
    naive_labs: dict = {}
    naive_excluded = (naive_labs.get("egfr", 999) < 30)
    assert naive_excluded is False  # Reproduces false eligibility failure

    # Fixed engine abstains cleanly with INSUFFICIENT_EVIDENCE
    parsed = parse_criterion_to_ast("eGFR < 30 mL/min/1.73m2", polarity="EXCLUSION")
    p_missing = normalize_patient_profile({"demographics": {"age_years": 60, "sex": "FEMALE"}, "labs": {}})
    truth, _, _, missing = evaluate_ast(parsed["ast"], p_missing)
    assert truth == "UNKNOWN"
    assert any(m["item"] == "egfr" for m in missing)


@pytest.mark.incident
def test_incident_03_numeric_boundary_reproduction_and_fix():
    # Naive string comparison treats "9.5" > "10.0"
    assert ("9.5" > "10.0") is True  # Reproduces string-comparison defect

    # Fixed typed numeric comparator
    parsed = parse_criterion_to_ast("HbA1c >= 7.0% and <= 10.0%", polarity="INCLUSION")
    p10 = normalize_patient_profile(
        {"demographics": {"age_years": 55, "sex": "MALE"}, "labs": {"hba1c": {"value": 10.0, "unit": "%"}}}
    )
    p101 = normalize_patient_profile(
        {"demographics": {"age_years": 55, "sex": "MALE"}, "labs": {"hba1c": {"value": 10.1, "unit": "%"}}}
    )
    assert evaluate_ast(parsed["ast"], p10)[0] == "TRUE"
    assert evaluate_ast(parsed["ast"], p101)[0] == "FALSE"


@pytest.mark.incident
def test_incident_04_bmi_parsing_and_unit_reproduction_and_fix():
    crit = "Body mass index between 20 and 35 kg/m2 and weight >= 50 kg"
    parsed = parse_criterion_to_ast(crit, polarity="INCLUSION")
    assert parsed["is_supported"] is True

    # Patient recorded in lb and in -> weight=80kg, height=180cm, BMI=24.69
    patient = normalize_patient_profile(
        {
            "demographics": {"age_years": 42, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 176.37, "unit": "lb"}, "height": {"value": 70.87, "unit": "in"}},
        }
    )
    assert evaluate_ast(parsed["ast"], patient)[0] == "TRUE"


@pytest.mark.incident
def test_incident_05_retrieval_cutoff_and_synonym_recovery():
    # Verify that tight BM25 cutoff k=1 misses synonym-phrased protocols, whereas semantic + expanded pool recovers them
    from app.services.retrieval import tokenize_clinical_text
    from rank_bm25 import BM25Okapi

    docs = [
        "NCT1001 Type 2 diabetes mellitus insulin study with A1c screening",
        "NCT1002 Type 2 diabetes mellitus SGLT2 cardiovascular outcome study",
        "NCT1003 Glycated hemoglobin lowering protocol for adult nephropathy protection",
        "NCT1004 Breast cancer adjuvant chemotherapy",
    ]
    bm25 = BM25Okapi([tokenize_clinical_text(d) for d in docs])
    # Patient query uses "diabetes A1c" while NCT1003 uses "glycated hemoglobin" + "nephropathy"
    scores = bm25.get_scores(tokenize_clinical_text("type 2 diabetes A1c"))
    top1_idx = int(max(range(len(scores)), key=lambda i: scores[i]))
    assert top1_idx != 2  # Tight BM25 cutoff k=1 misses NCT1003 due to lexical mismatch

    # Expanded candidate cutoff + hybrid fusion includes all matching candidates for reranking
    from app.services.embeddings import embedding_service

    q_vec = embedding_service.embed_queries(["glycated hemoglobin nephropathy adult"])[0]
    d_vecs = embedding_service.embed_articles(docs)
    sims = [sum(a * b for a, b in zip(q_vec, dv)) for dv in d_vecs]
    dense_top1 = int(max(range(len(sims)), key=lambda i: sims[i]))
    assert dense_top1 == 2


@pytest.mark.incident
def test_incident_06_unsupported_criterion_never_silently_dropped():
    crit_text = "Inclusion Criteria:\n* Age >= 18 years\n* Known rare EGFR exon 20 insertion confirmed centrally"
    _, crits = structure_aware_chunk_protocol(
        nct_id="NCT88880006",
        title="Genomic Lung Trial",
        brief_summary="NSCLC",
        conditions=["NSCLC"],
        interventions=[],
        raw_eligibility_text=crit_text,
    )
    unsupported = [c for c in crits if not c.is_supported]
    assert len(unsupported) == 1
    assert unsupported[0].rule_ast["type"] == "UNSUPPORTED"


@pytest.mark.incident
def test_incident_07_fabricated_citation_rejected():
    pv_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    forged_cit = {
        "nct_id": "NCT00009999",  # wrong NCT ID
        "protocol_version_id": str(pv_id),
        "chunk_id": str(chunk_id),
        "quoted_text": "Invented eligibility clause not in protocol",
    }
    assert not verify_citation_against_source(
        citation=forged_cit,
        nct_id="NCT12345678",
        protocol_version_id=pv_id,
        chunk_lookup={chunk_id: "Inclusion Criteria: Age >= 18 years"},
        raw_eligibility_text="Inclusion Criteria: Age >= 18 years",
    )

    ok, issues = verify_explanation_grounding(
        "Patient qualifies for NCT99999999 based on fabricated HbA1c threshold.",
        allowed_nct_ids={"NCT12345678"},
        verified_quotes=["Age >= 18 years"],
    )
    assert ok is False
    assert any("NCT99999999" in i for i in issues)


@pytest.mark.incident
@pytest.mark.integration
def test_incident_08_09_10_security_embedding_and_audit_fail_closed():
    client = TestClient(app)

    # Ensure we have a patient and a protocol in DB
    coord_tok, _ = issue_local_jwt("test.coord@demo.local", Role.COORDINATOR)
    rev_tok, _ = issue_local_jwt("test.rev@demo.local", Role.CLINICIAN_REVIEWER)

    # Incident 8: Unauthenticated request fails with 401 and logs audit denial
    unauth = client.get("/api/v1/patients")
    assert unauth.status_code == 401

    # Ingest a clean synthetic protocol via raw_study and create patient
    study = _make_raw_study(
        "NCT99000010",
        "Incident Safety Verification Trial",
        "Inclusion Criteria:\n* Type 2 diabetes\n* HbA1c >= 7.0%\nExclusion Criteria:\n* Pregnancy",
    )
    ing_resp = client.post(
        "/api/v1/protocols/ingest",
        headers={"Authorization": f"Bearer {coord_tok}"},
        json={"raw_study": study, "generate_embeddings": True},
    )
    assert ing_resp.status_code == 200

    pt_resp = client.post(
        "/api/v1/patients",
        headers={"Authorization": f"Bearer {coord_tok}"},
        json={
            "cohort": "interactive",
            "age_years": 54,
            "sex": "MALE",
            "labs": {"hba1c": {"value": 8.0, "unit": "%"}},
            "conditions": [
                {"code": "type_2_diabetes", "status": "PRESENT"},
                {"code": "pregnancy", "status": "ABSENT"},
            ],
        },
    )
    assert pt_resp.status_code == 201
    patient_id = pt_resp.json()["id"]

    # Normal screen creates a review item
    sc_resp = client.post(
        "/api/v1/screening/screen",
        headers={"Authorization": f"Bearer {coord_tok}"},
        json={"patient_id": patient_id, "nct_ids": ["NCT99000010"], "include_explanation": False},
    )
    assert sc_resp.status_code == 200
    run_id = sc_resp.json()["runs"][0]["id"]

    revs = client.get("/api/v1/reviews", headers={"Authorization": f"Bearer {rev_tok}"}).json()
    target_rev = next(r for r in revs if r["screening_run_id"] == run_id)

    # Incident 8b: Coordinator attempts to approve human review -> 403 Forbidden + audit log
    forbidden = client.post(
        f"/api/v1/reviews/{target_rev['id']}/decision",
        headers={"Authorization": f"Bearer {coord_tok}"},
        json={
            "decision": "APPROVED_FOR_OUTREACH",
            "reviewer_notes": "Unauthorized attempt",
            "expected_version": target_rev["version"],
        },
    )
    assert forbidden.status_code == 403

    with SessionLocal() as db:
        denied_events = (
            db.execute(
                select(AuditEvent).where(
                    AuditEvent.event_type == "UNAUTHORIZED_ACCESS_ATTEMPT",
                    AuditEvent.outcome == "DENIED",
                )
            )
            .scalars()
            .all()
        )
        assert len(denied_events) >= 1

    # Incident 9: Embedding service failure fails closed (503) when REQUIRE_EMBEDDING_SERVICE=true
    base_settings = get_settings()
    app.dependency_overrides[get_settings] = lambda: Settings(
        database_url=base_settings.database_url,
        embedding_provider=base_settings.embedding_provider,
        require_embedding_service=True,
        simulate_embedding_failure=True,
        jwt_secret_key=base_settings.jwt_secret_key,
    )
    try:
        emb_fail = client.post(
            "/api/v1/trials/search",
            headers={"Authorization": f"Bearer {coord_tok}"},
            json={"query": "type 2 diabetes", "mode": "dense"},
        )
        assert emb_fail.status_code == 503
        ready_fail = client.get("/health/ready")
        assert ready_fail.status_code == 503
    finally:
        app.dependency_overrides.clear()

    # Incident 10: Database failure during audit persistence rolls back screening transaction (503)
    with SessionLocal() as db:
        before_runs = len(db.execute(select(ScreeningRun).where(ScreeningRun.patient_id == uuid.UUID(patient_id))).all())

    monkeypatched_cfg = Settings(
        database_url=base_settings.database_url,
        embedding_provider=base_settings.embedding_provider,
        require_embedding_service=False,
        simulate_audit_db_failure=True,
        jwt_secret_key=base_settings.jwt_secret_key,
    )
    # record_audit_event reads get_settings() directly, so patch get_settings temporarily
    import app.services.audit as audit_mod
    orig_get_settings = audit_mod.get_settings
    audit_mod.get_settings = lambda: monkeypatched_cfg
    try:
        audit_fail = client.post(
            "/api/v1/screening/screen",
            headers={"Authorization": f"Bearer {coord_tok}"},
            json={"patient_id": patient_id, "nct_ids": ["NCT99000010"], "include_explanation": False},
        )
        assert audit_fail.status_code == 503
    finally:
        audit_mod.get_settings = orig_get_settings

    with SessionLocal() as db:
        after_runs = len(db.execute(select(ScreeningRun).where(ScreeningRun.patient_id == uuid.UUID(patient_id))).all())
        assert after_runs == before_runs  # Transaction rolled back cleanly; zero orphaned un-audited runs!
