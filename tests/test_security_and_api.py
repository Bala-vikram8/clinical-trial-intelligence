"""End-to-end API, RBAC, version management, audit hash-chain, and rate-limit tests."""
from __future__ import annotations

import pytest
from app.core.security import Role, issue_local_jwt
from app.main import app, rate_limiter
from fastapi.testclient import TestClient


@pytest.mark.integration
@pytest.mark.security
def test_api_end_to_end_versioning_review_and_audit_chain():
    client = TestClient(app)

    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200

    # Legacy /auth/token self-assigned role minting MUST be rejected (403)
    self_assign = client.post(
        "/api/v1/auth/token",
        json={"subject": "attacker@demo.local", "role": "admin"},
    )
    assert self_assign.status_code == 403

    # Authenticate server-bound development personas via /auth/dev-login
    t_coord = client.post(
        "/api/v1/auth/dev-login",
        json={"username": "coord.miller@demo.local", "password": "coord-demo-2026!"},
    ).json()["access_token"]
    t_rev = client.post(
        "/api/v1/auth/dev-login",
        json={"username": "dr.patel@demo.local", "password": "reviewer-demo-2026!"},
    ).json()["access_token"]
    t_aud = client.post(
        "/api/v1/auth/dev-login",
        json={"username": "audit.jones@demo.local", "password": "auditor-demo-2026!"},
    ).json()["access_token"]

    # Auditor cannot create patients (403)
    aud_create = client.post(
        "/api/v1/patients",
        headers={"Authorization": f"Bearer {t_aud}"},
        json={"age_years": 50, "sex": "MALE"},
    )
    assert aud_create.status_code == 403

    # Ingest v1 and v2 of same protocol to test version management
    study_v1 = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT99000020", "briefTitle": "Versioned Diabetes Trial"},
            "statusModule": {"overallStatus": "RECRUITING", "lastUpdatePostDateStruct": {"date": "2026-09-01"}},
            "conditionsModule": {"conditions": ["Type 2 Diabetes Mellitus"]},
            "eligibilityModule": {
                "eligibilityCriteria": "Inclusion Criteria:\n* Type 2 diabetes\n* HbA1c >= 7.0%\nExclusion Criteria:\n* Pregnancy",
                "sex": "ALL",
                "minimumAge": "18 Years",
                "maximumAge": "75 Years",
            },
        }
    }
    study_v2 = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT99000020", "briefTitle": "Versioned Diabetes Trial"},
            "statusModule": {"overallStatus": "RECRUITING", "lastUpdatePostDateStruct": {"date": "2026-11-01"}},
            "conditionsModule": {"conditions": ["Type 2 Diabetes Mellitus"]},
            "eligibilityModule": {
                "eligibilityCriteria": "Inclusion Criteria:\n* Type 2 diabetes\n* HbA1c >= 7.5%\n* Signed written informed consent\nExclusion Criteria:\n* Pregnancy",
                "sex": "ALL",
                "minimumAge": "18 Years",
                "maximumAge": "75 Years",
            },
        }
    }

    r1 = client.post(
        "/api/v1/protocols/ingest",
        headers={"Authorization": f"Bearer {t_coord}"},
        json={"raw_study": study_v1},
    )
    assert r1.status_code == 200
    r2 = client.post(
        "/api/v1/protocols/ingest",
        headers={"Authorization": f"Bearer {t_coord}"},
        json={"raw_study": study_v2},
    )
    assert r2.status_code == 200

    versions = client.get(
        "/api/v1/protocols/NCT99000020/versions",
        headers={"Authorization": f"Bearer {t_aud}"},
    ).json()
    assert len(versions) >= 2
    # Ensure latest version (with consent + HbA1c >= 7.5%) is active before testing rollback
    latest_id = max(versions, key=lambda v: v["version_number"])["id"]
    act_v2 = client.post(
        f"/api/v1/protocols/NCT99000020/versions/{latest_id}/activate",
        headers={"Authorization": f"Bearer {t_coord}"},
    )
    assert act_v2.status_code == 200
    assert act_v2.json()["is_active"] is True

    # Create patient with HbA1c 7.2% -> INELIGIBLE on v2 (>=7.5%), POTENTIALLY_ELIGIBLE if v1 activated (>=7.0%)
    pt = client.post(
        "/api/v1/patients",
        headers={"Authorization": f"Bearer {t_coord}"},
        json={
            "age_years": 52,
            "sex": "MALE",
            "labs": {"hba1c": {"value": 7.2, "unit": "%"}},
            "conditions": [
                {"code": "type_2_diabetes", "status": "PRESENT"},
                {"code": "pregnancy", "status": "ABSENT"},
            ],
        },
    ).json()

    sc_v2 = client.post(
        "/api/v1/screening/screen",
        headers={"Authorization": f"Bearer {t_coord}"},
        json={"patient_id": pt["id"], "nct_ids": ["NCT99000020"]},
    ).json()
    assert sc_v2["runs"][0]["outcome"] == "INELIGIBLE"

    # Rollback to v1
    v1_id = next(v["id"] for v in versions if v["version_number"] == 1)
    act_resp = client.post(
        f"/api/v1/protocols/NCT99000020/versions/{v1_id}/activate",
        headers={"Authorization": f"Bearer {t_coord}"},
    )
    assert act_resp.status_code == 200
    assert act_resp.json()["is_active"] is True

    sc_v1 = client.post(
        "/api/v1/screening/screen",
        headers={"Authorization": f"Bearer {t_coord}"},
        json={"patient_id": pt["id"], "nct_ids": ["NCT99000020"]},
    ).json()
    assert sc_v1["runs"][0]["outcome"] == "POTENTIALLY_ELIGIBLE"

    run_id = sc_v1["runs"][0]["id"]
    exp = client.post(
        f"/api/v1/screening/runs/{run_id}/explain",
        headers={"Authorization": f"Bearer {t_rev}"},
    )
    assert exp.status_code == 200
    assert exp.json()["citation_verified"] is True

    # Verify audit hash chain integrity across all events
    verify = client.get("/api/v1/audit/verify", headers={"Authorization": f"Bearer {t_aud}"})
    assert verify.status_code == 200
    assert verify.json()["chain_valid"] is True


@pytest.mark.security
def test_rate_limiter_enforces_429():
    client = TestClient(app)
    rate_limiter.configure(3)
    try:
        tok, _ = issue_local_jwt("ratelimit@demo.local", Role.AUDITOR)
        headers = {"Authorization": f"Bearer {tok}"}
        statuses = [client.get("/api/v1/auth/me", headers=headers).status_code for _ in range(5)]
        assert 429 in statuses
    finally:
        rate_limiter.configure(120)
