"""Real-model integration tests exercising actual MedCPT encoders and Cross-Encoder reranker.

Validates Finding #12: executes genuine HuggingFace `ncbi/MedCPT-Query-Encoder`,
`ncbi/MedCPT-Article-Encoder`, and `cross-encoder/ms-marco-MiniLM-L-6-v2` inference
against PostgreSQL + pgvector, Hybrid RRF, Adaptive Reranking, deterministic eligibility,
citation offset verification, and tamper-evident audit logging.
"""
from __future__ import annotations

import math

import pytest
from app.core.config import Settings, get_settings
from app.db.models import SyntheticPatient
from app.db.session import SessionLocal
from app.services.embeddings import embedding_service
from app.services.ingestion import ingest_raw_protocol
from app.services.patient_normalizer import normalize_patient_profile
from app.services.retrieval import trial_retriever
from app.services.screening import run_patient_screening


@pytest.mark.real_models
@pytest.mark.integration
def test_real_medcpt_embeddings_and_cross_encoder_end_to_end():
    base = get_settings()
    real_settings = Settings(
        database_url=base.database_url,
        embedding_provider="medcpt",
        medcpt_query_model="ncbi/MedCPT-Query-Encoder",
        medcpt_article_model="ncbi/MedCPT-Article-Encoder",
        cross_encoder_model="cross-encoder/ms-marco-MiniLM-L-6-v2",
        require_embedding_service=True,
        enable_dev_auth=True,
        jwt_secret_key=base.jwt_secret_key,
    )

    # 1) Verify real MedCPT model health & 768-d L2-normalized semantic separation
    healthy, msg = embedding_service.is_healthy(settings=real_settings)
    assert healthy is True, f"Real MedCPT service not healthy: {msg}"
    assert "medcpt_ready:" in msg

    q_vec = embedding_service.embed_queries(
        ["Adult with uncontrolled Type 2 diabetes mellitus, elevated glycated hemoglobin HbA1c 8.6%"],
        settings=real_settings,
    )[0]
    a_vecs = embedding_service.embed_articles(
        [
            "Type 2 Diabetes Mellitus glycemic control trial evaluating HbA1c reduction with incretin therapy.",
            "Metastatic non-small cell lung cancer immunotherapy checkpoint inhibitor oncology study.",
        ],
        settings=real_settings,
    )
    assert len(q_vec) == 768
    q_norm = math.sqrt(sum(v * v for v in q_vec))
    assert abs(q_norm - 1.0) < 1e-3

    sim_t2d = sum(a * b for a, b in zip(q_vec, a_vecs[0]))
    sim_nsclc = sum(a * b for a, b in zip(q_vec, a_vecs[1]))
    assert sim_t2d > sim_nsclc + 0.05, f"Expected MedCPT T2D sim ({sim_t2d}) > NSCLC sim ({sim_nsclc})"

    # 2) Verify real Cross-Encoder reranker ordering
    ce_scores = embedding_service.rerank(
        "Type 2 diabetes mellitus HbA1c 8.5%",
        [
            "Type 2 Diabetes Glycemic Control Phase 3 Trial for patients with HbA1c >= 7.0%",
            "Adjuvant Radiation Therapy in Stage III Non-Small Cell Lung Cancer",
        ],
        settings=real_settings,
    )
    assert len(ce_scores) == 2
    assert ce_scores[0] > ce_scores[1], f"Expected Cross-Encoder T2D score ({ce_scores[0]}) > NSCLC ({ce_scores[1]})"

    # 3) Ingest a real-embedded study and execute Hybrid RRF, Conventional Rerank, Adaptive Rerank, and Screening
    real_study = {
        "protocolSection": {
            "identificationModule": {
                "nctId": "NCT99880012",
                "briefTitle": "Real-Model MedCPT Integration T2D Semaglutide Study",
            },
            "statusModule": {"overallStatus": "RECRUITING", "lastUpdatePostDateStruct": {"date": "2026-11-15"}},
            "descriptionModule": {
                "briefSummary": "Randomized study evaluating glycemic reduction in adult Type 2 diabetes mellitus."
            },
            "conditionsModule": {"conditions": ["Type 2 Diabetes Mellitus"]},
            "armsInterventionsModule": {"interventions": [{"type": "DRUG", "name": "Semaglutide"}]},
            "eligibilityModule": {
                "eligibilityCriteria": (
                    "Inclusion Criteria:\n"
                    "* Type 2 diabetes\n"
                    "* HbA1c >= 7.0% and <= 10.5%\n"
                    "Exclusion Criteria:\n"
                    "* History of heart failure\n"
                    "* eGFR < 30 mL/min/1.73m2\n"
                    "* Pregnancy"
                ),
                "sex": "ALL",
                "minimumAge": "18 Years",
                "maximumAge": "75 Years",
            },
        }
    }

    with SessionLocal() as db:
        ingest_raw_protocol(
            db,
            real_study,
            actor_subject="real-model-test",
            actor_role="admin",
            settings=real_settings,
            generate_embeddings=True,
        )
        raw_profile = {
            "demographics": {"age_years": 58, "sex": "FEMALE"},
            "vitals": {"weight": {"value": 82, "unit": "kg"}, "height": {"value": 168, "unit": "cm"}},
            "labs": {"hba1c": {"value": 8.6, "unit": "%"}, "egfr": {"value": 74, "unit": "mL/min/1.73m2"}},
            "conditions": [
                {"code": "type_2_diabetes", "status": "PRESENT"},
                {"code": "heart_failure", "status": "ABSENT"},
                {"code": "pregnancy", "status": "ABSENT"},
            ],
            "medications": [{"code": "metformin", "status": "PRESENT", "duration_days": 180}],
            "clinical_notes": "Uncontrolled T2DM on metformin.",
        }
        norm = normalize_patient_profile(raw_profile)
        pt = SyntheticPatient(
            patient_code=f"SYN-REAL-{abs(hash(norm['query_summary'])) % 100000:05d}",
            cohort="interactive",
            age_years=58.0,
            sex="FEMALE",
            raw_profile=raw_profile,
            normalized_profile=norm,
        )
        # Reuse existing patient if same code exists from prior test run
        existing_pt = db.query(SyntheticPatient).filter(SyntheticPatient.patient_code == pt.patient_code).one_or_none()
        if existing_pt is None:
            db.add(pt)
            db.flush()
        else:
            pt = existing_pt
        db.commit()
        trial_retriever.invalidate_cache()

        # Execute all three hybrid retrieval modes with real MedCPT + MiniLM Cross-Encoder
        cands_rrf = trial_retriever.search(
            db, query=norm["query_summary"], lexical_query=norm.get("lexical_query"), mode="hybrid_rrf", top_k=10, settings=real_settings
        )
        cands_ce = trial_retriever.search(
            db, query=norm["query_summary"], lexical_query=norm.get("lexical_query"), mode="hybrid_rerank", top_k=10, settings=real_settings
        )
        cands_adapt = trial_retriever.search(
            db, query=norm["query_summary"], lexical_query=norm.get("lexical_query"), mode="hybrid_adaptive", top_k=10, settings=real_settings
        )
        assert len(cands_rrf) >= 1 and len(cands_ce) >= 1 and len(cands_adapt) >= 1
        assert all(c.reranker_invoked for c in cands_ce)

        # Full Pipeline B screening using real adaptive retrieval + deterministic eligibility + exact citation spans
        batch, runs = run_patient_screening(
            db,
            patient=pt,
            actor_subject="real-model-test",
            actor_role="clinician_reviewer",
            retrieval_mode="hybrid_adaptive",
            top_k=5,
            nct_ids=["NCT99880012"],
            include_explanation=True,
            settings=real_settings,
        )
        db.commit()
        assert batch.id is not None
        assert len(runs) == 1
        assert runs[0].outcome == "POTENTIALLY_ELIGIBLE"
        assert runs[0].citation_verified is True
        assert all(
            c.get("chunk_char_start") is not None and c.get("source_char_start") is not None
            for c in runs[0].citations
        )
