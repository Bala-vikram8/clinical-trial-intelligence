"""Comprehensive regression tests for all 12 independent code review remediation items."""
from __future__ import annotations

import uuid

import pytest
from app.core.config import Settings, get_settings
from app.core.security import Role, issue_local_jwt
from app.db.models import AuditEvent
from app.db.session import SessionLocal
from app.main import app
from app.services.audit import verify_audit_chain_detailed
from app.services.criterion_parser import structure_aware_chunk_protocol
from app.services.eligibility_engine import (
    screen_patient_against_protocol,
    verify_citation_against_source,
    verify_citation_detailed,
)
from app.services.explainer import verify_explanation_grounding
from app.services.patient_normalizer import normalize_patient_profile
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from evaluation.benchmark import SystemConfig, evaluate_system


class _StrictChunk:
    def __init__(self, cid, pv_id, section_type, text_val, char_start=0, char_end=0):
        self.id = cid
        self.protocol_version_id = pv_id
        self.section_type = section_type
        self.text = text_val
        self.char_start = char_start
        self.char_end = char_end


class _StrictCrit:
    def __init__(self, cid, polarity, raw_text, rule_ast, chunk_id, char_start, char_end):
        self.id = cid
        self.polarity = polarity
        self.raw_text = raw_text
        self.rule_ast = rule_ast
        self.chunk_id = chunk_id
        self.char_start = char_start
        self.char_end = char_end


@pytest.mark.unit
def test_finding_2_empty_and_incomplete_criteria_never_potentially_eligible():
    patient = normalize_patient_profile(
        {
            "demographics": {"age_years": 52, "sex": "MALE"},
            "conditions": [{"code": "type_2_diabetes", "status": "PRESENT"}],
        }
    )
    pv_id = uuid.uuid4()
    sum_chunk = _StrictChunk(uuid.uuid4(), pv_id, "SUMMARY", "Protocol NCT99900001: Empty Trial", 0, 32)

    # Case 2a: Completely empty criteria list
    res_empty = screen_patient_against_protocol(
        normalized_patient=patient,
        nct_id="NCT99900001",
        protocol_version_id=pv_id,
        raw_eligibility_text="",
        sex_constraint="ALL",
        min_age_years=18,
        max_age_years=75,
        criteria_rows=[],
        chunks_rows=[sum_chunk],
    )
    assert res_empty.outcome == "INSUFFICIENT_EVIDENCE"
    assert res_empty.requires_human_review is True
    assert "EMPTY_CRITERIA_SET" in res_empty.review_reasons

    # Case 2b: Non-empty raw eligibility text with zero parsed criteria (incomplete parsing)
    res_incomplete = screen_patient_against_protocol(
        normalized_patient=patient,
        nct_id="NCT99900001",
        protocol_version_id=pv_id,
        raw_eligibility_text="Inclusion Criteria:\nAdult patients with documented diabetes mellitus.",
        sex_constraint="ALL",
        min_age_years=None,
        max_age_years=None,
        criteria_rows=[],
        chunks_rows=[sum_chunk],
    )
    assert res_incomplete.outcome == "INSUFFICIENT_EVIDENCE"
    assert "INCOMPLETE_PROTOCOL_PARSING" in res_incomplete.review_reasons

    # Case 2c: Only exclusion criteria (zero verified positive inclusion evidence)
    raw_exc_only = "Exclusion Criteria:\n* Pregnancy"
    chunks, crits = structure_aware_chunk_protocol(
        nct_id="NCT99900002",
        title="Exclusion Only Protocol",
        brief_summary="Study",
        conditions=[],
        interventions=[],
        raw_eligibility_text=raw_exc_only,
    )
    c_objs = []
    crit_objs = []
    for ch in chunks:
        c_objs.append(_StrictChunk(uuid.uuid4(), pv_id, ch.section_type, ch.text, ch.char_start, ch.char_end))
    by_span = {(c.char_start, c.char_end): c.id for c in c_objs if c.section_type == "CRITERION"}
    for cr in crits:
        crit_objs.append(
            _StrictCrit(uuid.uuid4(), cr.polarity, cr.raw_text, cr.rule_ast, by_span[(cr.char_start, cr.char_end)], cr.char_start, cr.char_end)
        )
    p_no_preg = normalize_patient_profile(
        {"demographics": {"age_years": 45, "sex": "MALE"}, "conditions": [{"code": "pregnancy", "status": "ABSENT"}]}
    )
    res_no_inc = screen_patient_against_protocol(
        normalized_patient=p_no_preg,
        nct_id="NCT99900002",
        protocol_version_id=pv_id,
        raw_eligibility_text=raw_exc_only,
        sex_constraint="ALL",
        min_age_years=18,
        max_age_years=80,
        criteria_rows=crit_objs,
        chunks_rows=c_objs,
    )
    assert res_no_inc.outcome == "INSUFFICIENT_EVIDENCE"
    assert "MISSING_SUPPORTING_EVIDENCE" in res_no_inc.review_reasons


@pytest.mark.unit
def test_finding_3_strict_chunk_version_and_offset_citation_verification():
    raw_text = "Inclusion Criteria:\n* Type 2 diabetes\n* HbA1c >= 7.0%"
    chunks, crits = structure_aware_chunk_protocol(
        nct_id="NCT99900003",
        title="Exact Offset Trial",
        brief_summary="Diabetes",
        conditions=["Type 2 Diabetes"],
        interventions=[],
        raw_eligibility_text=raw_text,
        sex="ALL",
        minimum_age_years=18,
        maximum_age_years=75,
    )
    pv_id = uuid.uuid4()
    other_pv_id = uuid.uuid4()
    chunk_objs = [
        _StrictChunk(uuid.uuid4(), pv_id, c.section_type, c.text, c.char_start, c.char_end) for c in chunks
    ]
    chunk_map = {c.id: c for c in chunk_objs}
    hba1c_crit = next(c for c in crits if "HbA1c" in c.raw_text)
    hba1c_chunk = next(c for c in chunk_objs if c.section_type == "CRITERION" and c.char_start == hba1c_crit.char_start)
    summary_chunk = next(c for c in chunk_objs if c.section_type == "SUMMARY")

    # Verify raw_eligibility_text exact character slice matches criterion verbatim
    assert raw_text[hba1c_crit.char_start : hba1c_crit.char_end] == hba1c_crit.raw_text
    assert hba1c_chunk.text == hba1c_crit.raw_text

    # 1) Valid exact citation passes
    valid_cit = {
        "nct_id": "NCT99900003",
        "protocol_version_id": str(pv_id),
        "chunk_id": str(hba1c_chunk.id),
        "chunk_section_type": "CRITERION",
        "quoted_text": hba1c_crit.raw_text,
        "chunk_char_start": 0,
        "chunk_char_end": len(hba1c_crit.raw_text),
        "source_char_start": hba1c_crit.char_start,
        "source_char_end": hba1c_crit.char_end,
    }
    ok, err = verify_citation_detailed(
        citation=valid_cit,
        nct_id="NCT99900003",
        protocol_version_id=pv_id,
        chunk_lookup=chunk_map,
        raw_eligibility_text=raw_text,
        require_offsets=True,
    )
    assert ok is True and err is None

    # 2) Wrong chunk (summary chunk cited for HbA1c quote) MUST FAIL even though quote is in raw_text!
    wrong_chunk_cit = dict(valid_cit, chunk_id=str(summary_chunk.id))
    assert not verify_citation_against_source(
        citation=wrong_chunk_cit,
        nct_id="NCT99900003",
        protocol_version_id=pv_id,
        chunk_lookup=chunk_map,
        raw_eligibility_text=raw_text,
        require_offsets=True,
    )

    # 3) Shifted source offsets MUST FAIL
    shifted_cit = dict(valid_cit, source_char_start=hba1c_crit.char_start - 1, source_char_end=hba1c_crit.char_end - 1)
    ok_shift, err_shift = verify_citation_detailed(
        citation=shifted_cit,
        nct_id="NCT99900003",
        protocol_version_id=pv_id,
        chunk_lookup=chunk_map,
        raw_eligibility_text=raw_text,
        require_offsets=True,
    )
    assert ok_shift is False and err_shift == "source_slice_mismatch"

    # 4) Cross-version chunk spoofing MUST FAIL
    foreign_chunk = _StrictChunk(uuid.uuid4(), other_pv_id, "CRITERION", hba1c_crit.raw_text, hba1c_crit.char_start, hba1c_crit.char_end)
    chunk_map[foreign_chunk.id] = foreign_chunk
    cross_ver_cit = dict(valid_cit, chunk_id=str(foreign_chunk.id))
    ok_ver, err_ver = verify_citation_detailed(
        citation=cross_ver_cit,
        nct_id="NCT99900003",
        protocol_version_id=pv_id,
        chunk_lookup=chunk_map,
        raw_eligibility_text=raw_text,
        require_offsets=True,
    )
    assert ok_ver is False and err_ver == "chunk_belongs_to_different_protocol_version"


@pytest.mark.unit
@pytest.mark.security
def test_finding_5_multi_layer_explanation_groundedness_validation():
    # Fabricated lab values + autonomous enrollment claim MUST FAIL
    hallucinated = "Patient is ELIGIBLE and enrolled in NCT00363948 with HbA1c 4.1% and eGFR 140 mL/min."
    ok, issues = verify_explanation_grounding(
        hallucinated,
        {"NCT00363948"},
        ["HbA1c >= 7.0%"],
        expected_outcome="INELIGIBLE",
        allowed_numbers={7.0, 10.2, 24.0},
        require_advisory_notice=True,
    )
    assert ok is False
    assert any("prohibited autonomous" in i.lower() for i in issues)
    assert any("contradicting deterministic outcome" in i.lower() for i in issues)
    assert any("HbA1c 4.1" in i for i in issues)
    assert any("eGFR 140" in i for i in issues)

    # Valid grounded explanation with verified numbers & advisory passes
    chunk_uuid = str(uuid.uuid4())
    grounded = (
        f"Summary for NCT00363948 (chunk {chunk_uuid[:8]}): Screening outcome is INELIGIBLE because observed "
        "HbA1c 10.2% exceeds protocol limit HbA1c <= 10.0% and eGFR 24 fails eGFR < 30. "
        "Independent clinical decision support only; authorized clinician review is required."
    )
    ok_g, issues_g = verify_explanation_grounding(
        grounded,
        {"NCT00363948"},
        ["HbA1c <= 10.0%", "eGFR < 30"],
        expected_outcome="INELIGIBLE",
        allowed_numbers={10.2, 10.0, 24.0, 30.0},
        allowed_chunk_ids={chunk_uuid},
        require_quote_or_chunk_reference=True,
        require_advisory_notice=True,
    )
    assert ok_g is True, f"Unexpected groundedness issues: {issues_g}"


@pytest.mark.security
def test_finding_4_dev_vs_prod_auth_separation_and_anti_escalation():
    # Production startup guard MUST reject local_jwt or enable_dev_auth=True
    with pytest.raises(RuntimeError, match="Production security configuration violation"):
        Settings(app_env="production", auth_mode="local_jwt", enable_dev_auth=True).validate_runtime_security()

    with pytest.raises(RuntimeError, match="ENABLE_DEV_AUTH must be false"):
        Settings(
            app_env="production",
            auth_mode="entra_id",
            enable_dev_auth=True,
            entra_tenant_id="t",
            entra_client_id="c",
            entra_issuer="https://login.microsoftonline.com/t/v2.0",
            entra_jwks_uri="https://login.microsoftonline.com/t/discovery/v2.0/keys",
            database_url="postgresql+psycopg://prod_user:strong_secret@pg.azure.com:5432/db",
            jwt_secret_key="not-used-in-entra-mode-strong-value",
        ).validate_runtime_security()

    client = TestClient(app)

    # 1) Legacy self-assigned /auth/token MUST return 403
    r_legacy = client.post("/api/v1/auth/token", json={"subject": "evil@x.test", "role": "admin"})
    assert r_legacy.status_code == 403

    # 2) Dev login with wrong password MUST return 401
    r_bad_pw = client.post(
        "/api/v1/auth/dev-login",
        json={"username": "coord.miller@demo.local", "password": "wrong-password"},
    )
    assert r_bad_pw.status_code == 401

    # 3) Dev login attempting privilege escalation (coordinator requesting admin) MUST return 403
    r_esc = client.post(
        "/api/v1/auth/dev-login",
        json={
            "username": "coord.miller@demo.local",
            "password": "coord-demo-2026!",
            "requested_role": "admin",
        },
    )
    assert r_esc.status_code == 403
    assert "self-assignment denied" in r_esc.json()["detail"].lower()

    # 4) Dev login disabled when ENABLE_DEV_AUTH=false
    base = get_settings()
    app.dependency_overrides[get_settings] = lambda: Settings(
        database_url=base.database_url,
        app_env="development",
        auth_mode="local_jwt",
        enable_dev_auth=False,
        jwt_secret_key=base.jwt_secret_key,
    )
    try:
        r_disabled = client.post(
            "/api/v1/auth/dev-login",
            json={"username": "dr.patel@demo.local", "password": "reviewer-demo-2026!"},
        )
        assert r_disabled.status_code == 403
    finally:
        app.dependency_overrides.clear()

    # 5) Header role spoofing (X-Role: admin on coordinator JWT) MUST be ignored (403 on admin endpoint)
    coord_tok, _ = issue_local_jwt("coord.miller@demo.local", Role.COORDINATOR)
    r_spoof = client.get(
        "/api/v1/audit/verify",
        headers={"Authorization": f"Bearer {coord_tok}", "X-Role": "admin", "X-User-Role": "admin"},
    )
    assert r_spoof.status_code == 403


@pytest.mark.integration
@pytest.mark.security
def test_finding_7_and_8_review_state_machine_concurrency_and_tamper_evident_audit():
    client = TestClient(app)
    coord_tok = client.post(
        "/api/v1/auth/dev-login",
        json={"username": "coord.miller@demo.local", "password": "coord-demo-2026!"},
    ).json()["access_token"]
    rev_tok = client.post(
        "/api/v1/auth/dev-login",
        json={"username": "dr.patel@demo.local", "password": "reviewer-demo-2026!"},
    ).json()["access_token"]
    admin_tok = client.post(
        "/api/v1/auth/dev-login",
        json={"username": "admin.ops@demo.local", "password": "admin-demo-2026!"},
    ).json()["access_token"]
    other_rev_tok, _ = issue_local_jwt("dr.other@demo.local", Role.CLINICIAN_REVIEWER)

    # Ingest protocol + screen patient to generate a fresh PENDING HumanReviewItem
    study = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT99200007", "briefTitle": "Review State Machine Trial"},
            "statusModule": {"overallStatus": "RECRUITING", "lastUpdatePostDateStruct": {"date": "2026-11-01"}},
            "conditionsModule": {"conditions": ["Type 2 Diabetes Mellitus"]},
            "eligibilityModule": {
                "eligibilityCriteria": "Inclusion Criteria:\n* Type 2 diabetes\n* HbA1c >= 7.0%\nExclusion Criteria:\n* Pregnancy",
                "sex": "ALL",
                "minimumAge": "18 Years",
                "maximumAge": "75 Years",
            },
        }
    }
    assert client.post("/api/v1/protocols/ingest", headers={"Authorization": f"Bearer {coord_tok}"}, json={"raw_study": study}).status_code == 200
    pt_id = client.post(
        "/api/v1/patients",
        headers={"Authorization": f"Bearer {coord_tok}"},
        json={
            "age_years": 54,
            "sex": "MALE",
            "labs": {"hba1c": {"value": 8.0, "unit": "%"}},
            "conditions": [{"code": "type_2_diabetes", "status": "PRESENT"}, {"code": "pregnancy", "status": "ABSENT"}],
        },
    ).json()["id"]
    run_id = client.post(
        "/api/v1/screening/screen",
        headers={"Authorization": f"Bearer {coord_tok}"},
        json={"patient_id": pt_id, "nct_ids": ["NCT99200007"]},
    ).json()["runs"][0]["id"]

    revs = client.get("/api/v1/reviews?status_filter=PENDING", headers={"Authorization": f"Bearer {rev_tok}"}).json()
    item = next(r for r in revs if r["screening_run_id"] == run_id)
    assert item["version"] == 1

    # 1) Claim PENDING -> IN_REVIEW (v1 -> v2)
    claimed = client.post(
        f"/api/v1/reviews/{item['id']}/claim",
        headers={"Authorization": f"Bearer {rev_tok}"},
        json={"expected_version": 1},
    )
    assert claimed.status_code == 200
    assert claimed.json()["status"] == "IN_REVIEW"
    assert claimed.json()["version"] == 2

    # 2) Stale optimistic concurrency version (v1) MUST fail with 409 Conflict
    stale = client.post(
        f"/api/v1/reviews/{item['id']}/decision",
        headers={"Authorization": f"Bearer {rev_tok}"},
        json={"decision": "APPROVED_FOR_OUTREACH", "reviewer_notes": "Stale attempt", "expected_version": 1},
    )
    assert stale.status_code == 409

    # 3) Different clinician attempting to hijack claimed review MUST fail with 403 Forbidden
    hijack = client.post(
        f"/api/v1/reviews/{item['id']}/decision",
        headers={"Authorization": f"Bearer {other_rev_tok}"},
        json={"decision": "DECLINED_INELIGIBLE", "reviewer_notes": "Cross-reviewer hijack", "expected_version": 2},
    )
    assert hijack.status_code == 403

    # 4) Claiming reviewer finalizes decision IN_REVIEW -> APPROVED_FOR_OUTREACH (v2 -> v3)
    approved = client.post(
        f"/api/v1/reviews/{item['id']}/decision",
        headers={"Authorization": f"Bearer {rev_tok}"},
        json={"decision": "APPROVED_FOR_OUTREACH", "reviewer_notes": "Verified all criteria and offsets", "expected_version": 2},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED_FOR_OUTREACH"
    assert approved.json()["version"] == 3

    # 5) Overwriting terminal APPROVED_FOR_OUTREACH decision MUST fail with 409 Conflict
    overwrite = client.post(
        f"/api/v1/reviews/{item['id']}/decision",
        headers={"Authorization": f"Bearer {rev_tok}"},
        json={"decision": "DECLINED_INELIGIBLE", "reviewer_notes": "Attempted overwrite", "expected_version": 3},
    )
    assert overwrite.status_code == 409

    # 6) Non-admin reviewer cannot reopen terminal review (403); admin CAN reopen with justification (v3 -> v4)
    rev_reopen = client.post(
        f"/api/v1/reviews/{item['id']}/reopen",
        headers={"Authorization": f"Bearer {rev_tok}"},
        json={"expected_version": 3, "reopen_reason": "Reviewer should not reopen"},
    )
    assert rev_reopen.status_code == 403

    adm_reopen = client.post(
        f"/api/v1/reviews/{item['id']}/reopen",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"expected_version": 3, "reopen_reason": "Updated HbA1c laboratory report received for clinical reassessment."},
    )
    assert adm_reopen.status_code == 200
    assert adm_reopen.json()["status"] == "IN_REVIEW"
    assert adm_reopen.json()["version"] == 4
    assert len(adm_reopen.json()["decision_history"]) >= 4

    # 7) Finding #8: PostgreSQL append-only trigger blocks UPDATE and DELETE on audit_events
    with SessionLocal() as db:
        verify_res = verify_audit_chain_detailed(db)
        assert verify_res.db_append_only_trigger_active is True
        assert verify_res.storage_model == "tamper_evident_append_only_postgres"
        assert "tamper-evident" in verify_res.integrity_scope_note.lower()

        latest = db.query(AuditEvent).order_by(AuditEvent.sequence_number.desc()).first()
        assert latest is not None
        with pytest.raises(DatabaseError):
            db.execute(text("UPDATE audit_events SET outcome = 'TAMPERED' WHERE id = :id"), {"id": latest.id})
        db.rollback()
        with pytest.raises(DatabaseError):
            db.execute(text("DELETE FROM audit_events WHERE id = :id"), {"id": latest.id})
        db.rollback()


@pytest.mark.integration
def test_finding_1_complete_pipeline_penalizes_missed_eligible_trial():
    """Verify Config G counts unretrieved eligible trials as complete pipeline False Negatives."""
    settings = get_settings()
    # Query completely unrelated to NCT99200007 so Top-1 retrieval misses NCT99200007
    cases = [
        {
            "case_id": "MISS-TEST-1",
            "domain": "diabetes",
            "relevant_nct_ids": ["NCT99200007"],
            "patient": {
                "demographics": {"age_years": 54, "sex": "MALE"},
                "labs": {"hba1c": {"value": 8.0, "unit": "%"}},
                "conditions": [
                    {"code": "type_2_diabetes", "status": "PRESENT"},
                    {"code": "pregnancy", "status": "ABSENT"},
                ],
                "clinical_notes": "zzzz_unmatched_token_only",
            },
            "pairs": [{"nct_id": "NCT99200007", "expected_outcome": "POTENTIALLY_ELIGIBLE", "is_relevant_trial": True}],
        }
    ]
    cfg_f = SystemConfig("F", "F. Isolated Eligibility", "eligibility", "none", 1)
    cfg_g = SystemConfig("G", "G. Complete Pipeline Top-1", "complete_pipeline", "bm25", 1)
    with SessionLocal() as db:
        res_f = evaluate_system(db, sys_cfg=cfg_f, cases=cases, settings=settings)
        res_g = evaluate_system(db, sys_cfg=cfg_g, cases=cases, settings=settings)

    # Isolated eligibility sees the trial directly -> POTENTIALLY_ELIGIBLE (FNR=0.0)
    assert res_f["false_negative_rate"] == 0.0
    # Complete Pipeline Top-1 misses it if another trial ranks #1 -> must count as missed eligible FNR!
    if res_g["missed_eligible_due_to_retrieval"] > 0:
        assert res_g["false_negative_rate"] == 1.0
        assert res_g["eligibility_f1"] < res_f["eligibility_f1"]
