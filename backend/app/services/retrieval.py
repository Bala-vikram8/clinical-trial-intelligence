from __future__ import annotations

import math
import re
import time
from collections import defaultdict
from dataclasses import dataclass
from threading import Lock
from typing import Any
from uuid import UUID

from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.telemetry import metrics_registry
from app.db.models import Protocol, ProtocolChunk, ProtocolVersion
from app.services.embeddings import EmbeddingServiceUnavailableError, embedding_service

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
_STOPWORDS = {
    "patient",
    "patients",
    "age",
    "years",
    "year",
    "yo",
    "diagnoses",
    "diagnosis",
    "medications",
    "labs",
    "vitals",
    "unavailable",
    "none",
    "documented",
    "history",
    "and",
    "with",
    "the",
    "for",
    "from",
    "without",
}


def tokenize_clinical_text(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


@dataclass
class RetrievedTrialCandidate:
    nct_id: str
    protocol_id: UUID
    protocol_version_id: UUID
    version_number: int
    title: str
    phase: str | None
    status: str | None
    conditions: list[str]
    best_passage: str
    bm25_rank: int | None = None
    bm25_score: float | None = None
    dense_rank: int | None = None
    dense_score: float | None = None
    rrf_rank: int | None = None
    rrf_score: float | None = None
    rerank_rank: int | None = None
    rerank_score: float | None = None
    reranker_invoked: bool = False
    rerank_trigger_reason: str | None = None


class HybridTrialRetriever:
    """BM25 + pgvector MedCPT dense retrieval + RRF + CrossEncoder reranking over active protocol chunks."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._bm25: BM25Okapi | None = None
        self._chunk_meta: list[dict[str, Any]] = []
        self._corpus_signature: tuple[int, str] | None = None

    def invalidate_cache(self) -> None:
        with self._lock:
            self._bm25 = None
            self._chunk_meta = []
            self._corpus_signature = None

    def _ensure_bm25_index(self, db: Session) -> None:
        rows = db.execute(
            select(
                ProtocolChunk.id,
                ProtocolChunk.protocol_version_id,
                ProtocolChunk.nct_id,
                ProtocolChunk.section_type,
                ProtocolChunk.text,
                Protocol.id.label("protocol_id"),
                Protocol.title,
                Protocol.phase,
                Protocol.status,
                Protocol.conditions,
                ProtocolVersion.version_number,
            )
            .join(ProtocolVersion, ProtocolChunk.protocol_version_id == ProtocolVersion.id)
            .join(Protocol, ProtocolVersion.protocol_id == Protocol.id)
            .where(ProtocolVersion.is_active.is_(True))
            .where(ProtocolChunk.section_type.in_(["SUMMARY", "INCLUSION", "EXCLUSION"]))
            .order_by(ProtocolChunk.nct_id, ProtocolChunk.chunk_index)
        ).all()

        sig = (len(rows), str(rows[-1].id) if rows else "empty")
        with self._lock:
            if self._bm25 is not None and self._corpus_signature == sig:
                return
            tokenized = [tokenize_clinical_text(r.text) or ["empty"] for r in rows]
            self._bm25 = BM25Okapi(tokenized) if tokenized else None
            self._chunk_meta = [
                {
                    "chunk_id": r.id,
                    "protocol_version_id": r.protocol_version_id,
                    "nct_id": r.nct_id,
                    "section_type": r.section_type,
                    "text": r.text,
                    "protocol_id": r.protocol_id,
                    "title": r.title,
                    "phase": r.phase,
                    "status": r.status,
                    "conditions": r.conditions or [],
                    "version_number": r.version_number,
                }
                for r in rows
            ]
            self._corpus_signature = sig

    def _bm25_search(
        self,
        db: Session,
        query: str,
        top_k: int,
        status_filter: str | None = None,
        condition_filter: str | None = None,
    ) -> dict[str, tuple[int, float, dict[str, Any]]]:
        t0 = time.perf_counter()
        self._ensure_bm25_index(db)
        with self._lock:
            bm25 = self._bm25
            meta_list = self._chunk_meta
        if bm25 is None or not meta_list:
            return {}

        q_tokens = tokenize_clinical_text(query) or ["clinical"]
        scores = bm25.get_scores(q_tokens)

        best_per_nct: dict[str, tuple[float, dict[str, Any]]] = {}
        for meta, sc in zip(meta_list, scores):
            if status_filter and (meta["status"] or "").upper() != status_filter.upper():
                continue
            if condition_filter:
                cond_joined = " ".join(meta["conditions"]).lower()
                if condition_filter.lower() not in cond_joined and condition_filter.lower() not in meta["title"].lower():
                    continue
            nct = meta["nct_id"]
            score_val = float(sc)
            prev = best_per_nct.get(nct)
            if prev is None or score_val > prev[0]:
                best_per_nct[nct] = (score_val, meta)

        ranked = sorted(best_per_nct.items(), key=lambda kv: kv[1][0], reverse=True)[:top_k]
        metrics_registry.record_stage("retrieval_bm25", (time.perf_counter() - t0) * 1000.0)
        return {
            nct: (rank_idx + 1, round(sc, 6), meta)
            for rank_idx, (nct, (sc, meta)) in enumerate(ranked)
        }

    def _dense_search(
        self,
        db: Session,
        query: str,
        top_k: int,
        settings: Settings,
        status_filter: str | None = None,
        condition_filter: str | None = None,
    ) -> dict[str, tuple[int, float, dict[str, Any]]]:
        t0 = time.perf_counter()
        query_vec = embedding_service.embed_queries([query], settings=settings)[0]
        dist_expr = ProtocolChunk.embedding.cosine_distance(query_vec)

        stmt = (
            select(
                ProtocolChunk.id,
                ProtocolChunk.protocol_version_id,
                ProtocolChunk.nct_id,
                ProtocolChunk.section_type,
                ProtocolChunk.text,
                Protocol.id.label("protocol_id"),
                Protocol.title,
                Protocol.phase,
                Protocol.status,
                Protocol.conditions,
                ProtocolVersion.version_number,
                (1.0 - dist_expr).label("similarity"),
            )
            .join(ProtocolVersion, ProtocolChunk.protocol_version_id == ProtocolVersion.id)
            .join(Protocol, ProtocolVersion.protocol_id == Protocol.id)
            .where(ProtocolVersion.is_active.is_(True))
            .where(ProtocolChunk.embedding.is_not(None))
            .where(ProtocolChunk.section_type.in_(["SUMMARY", "INCLUSION"]))
        )
        if status_filter:
            stmt = stmt.where(Protocol.status == status_filter.upper())

        stmt = stmt.order_by(dist_expr.asc()).limit(max(top_k * 4, 80))
        rows = db.execute(stmt).all()

        best_per_nct: dict[str, tuple[float, dict[str, Any]]] = {}
        for r in rows:
            conds = r.conditions or []
            if condition_filter:
                cond_joined = " ".join(conds).lower()
                if condition_filter.lower() not in cond_joined and condition_filter.lower() not in r.title.lower():
                    continue
            sim = float(r.similarity)
            meta = {
                "chunk_id": r.id,
                "protocol_version_id": r.protocol_version_id,
                "nct_id": r.nct_id,
                "section_type": r.section_type,
                "text": r.text,
                "protocol_id": r.protocol_id,
                "title": r.title,
                "phase": r.phase,
                "status": r.status,
                "conditions": conds,
                "version_number": r.version_number,
            }
            prev = best_per_nct.get(r.nct_id)
            if prev is None or sim > prev[0]:
                best_per_nct[r.nct_id] = (sim, meta)

        ranked = sorted(best_per_nct.items(), key=lambda kv: kv[1][0], reverse=True)[:top_k]
        metrics_registry.record_stage("retrieval_dense", (time.perf_counter() - t0) * 1000.0)
        return {
            nct: (rank_idx + 1, round(sim, 6), meta)
            for rank_idx, (nct, (sim, meta)) in enumerate(ranked)
        }

    def search(
        self,
        db: Session,
        *,
        query: str,
        lexical_query: str | None = None,
        mode: str = "hybrid_adaptive",  # bm25 | dense | hybrid_rrf | hybrid_rerank | hybrid_adaptive
        top_k: int = 10,
        status_filter: str | None = None,
        condition_filter: str | None = None,
        settings: Settings | None = None,
    ) -> list[RetrievedTrialCandidate]:
        cfg = settings or get_settings()
        cand_bm25_k = max(cfg.bm25_candidate_k, top_k * 2)
        cand_dense_k = max(cfg.dense_candidate_k, top_k * 2)

        bm25_hits: dict[str, tuple[int, float, dict[str, Any]]] = {}
        dense_hits: dict[str, tuple[int, float, dict[str, Any]]] = {}

        if mode in {"bm25", "hybrid_rrf", "hybrid_rerank", "hybrid_adaptive"}:
            bm25_hits = self._bm25_search(
                db,
                lexical_query or query,
                top_k=cand_bm25_k,
                status_filter=status_filter,
                condition_filter=condition_filter,
            )

        if mode in {"dense", "hybrid_rrf", "hybrid_rerank", "hybrid_adaptive"}:
            try:
                dense_hits = self._dense_search(
                    db,
                    query,
                    top_k=cand_dense_k,
                    settings=cfg,
                    status_filter=status_filter,
                    condition_filter=condition_filter,
                )
            except EmbeddingServiceUnavailableError:
                if cfg.require_embedding_service or mode == "dense":
                    raise
                dense_hits = {}

        all_ncts = set(bm25_hits.keys()) | set(dense_hits.keys())
        if not all_ncts:
            return []

        t_rrf = time.perf_counter()
        rrf_scores: dict[str, float] = defaultdict(float)
        meta_by_nct: dict[str, dict[str, Any]] = {}
        for nct in all_ncts:
            if nct in bm25_hits:
                rank, _, meta = bm25_hits[nct]
                rrf_scores[nct] += 0.75 / (cfg.rrf_k + rank)
                meta_by_nct[nct] = meta
            if nct in dense_hits:
                rank, _, meta = dense_hits[nct]
                rrf_scores[nct] += 1.5 / (cfg.rrf_k + rank)
                if nct not in meta_by_nct or meta.get("section_type") == "SUMMARY":
                    meta_by_nct[nct] = meta

        # Fetch SUMMARY text per matched protocol_version for rich cross-encoder context
        pv_ids = [meta_by_nct[n]["protocol_version_id"] for n in all_ncts]
        summary_rows = db.execute(
            select(ProtocolChunk.protocol_version_id, ProtocolChunk.text)
            .where(ProtocolChunk.protocol_version_id.in_(pv_ids))
            .where(ProtocolChunk.section_type == "SUMMARY")
        ).all()
        summary_by_pv = {r.protocol_version_id: r.text for r in summary_rows}

        if mode == "bm25":
            ordered_ncts = sorted(bm25_hits.keys(), key=lambda n: bm25_hits[n][0])
        elif mode == "dense":
            ordered_ncts = sorted(dense_hits.keys(), key=lambda n: dense_hits[n][0])
        else:
            ordered_ncts = sorted(all_ncts, key=lambda n: rrf_scores[n], reverse=True)
            metrics_registry.record_stage("retrieval_rrf", (time.perf_counter() - t_rrf) * 1000.0)

        is_hybrid = mode in {"hybrid_rrf", "hybrid_rerank", "hybrid_adaptive"}
        candidates: list[RetrievedTrialCandidate] = []
        for idx, nct in enumerate(ordered_ncts):
            m = meta_by_nct[nct]
            b_hit = bm25_hits.get(nct)
            d_hit = dense_hits.get(nct)
            rich_passage = summary_by_pv.get(m["protocol_version_id"]) or m["text"]
            candidates.append(
                RetrievedTrialCandidate(
                    nct_id=nct,
                    protocol_id=m["protocol_id"],
                    protocol_version_id=m["protocol_version_id"],
                    version_number=m["version_number"],
                    title=m["title"],
                    phase=m["phase"],
                    status=m["status"],
                    conditions=m["conditions"],
                    best_passage=rich_passage,
                    bm25_rank=b_hit[0] if b_hit else None,
                    bm25_score=b_hit[1] if b_hit else None,
                    dense_rank=d_hit[0] if d_hit else None,
                    dense_score=d_hit[1] if d_hit else None,
                    rrf_rank=idx + 1 if is_hybrid else None,
                    rrf_score=round(rrf_scores[nct], 6) if is_hybrid else None,
                )
            )

        def _apply_cross_encoder(pool: list[RetrievedTrialCandidate], trigger_reason: str) -> list[RetrievedTrialCandidate]:
            t_rerank = time.perf_counter()
            ce_query = lexical_query or query
            passages = [
                f"{c.title} | Conditions: {', '.join(c.conditions[:5])}\n{c.best_passage[:500]}"
                for c in pool
            ]
            raw_ce_scores = embedding_service.rerank(ce_query, passages, settings=cfg)
            max_rrf = max((c.rrf_score or 0.0 for c in pool), default=1.0) or 1.0
            for cand, rscore in zip(pool, raw_ce_scores):
                ce_prob = 1.0 / (1.0 + math.exp(-max(-10.0, min(10.0, float(rscore)))))
                rrf_norm = (cand.rrf_score or 0.0) / max_rrf
                cand.rerank_score = round(0.72 * rrf_norm + 0.28 * ce_prob, 6)
                cand.reranker_invoked = True
                cand.rerank_trigger_reason = trigger_reason
            pool.sort(key=lambda c: c.rerank_score if c.rerank_score is not None else -1e9, reverse=True)
            for r_idx, cand in enumerate(pool):
                cand.rerank_rank = r_idx + 1
            metrics_registry.record_stage("rerank_cross_encoder", (time.perf_counter() - t_rerank) * 1000.0)
            return pool

        if mode == "hybrid_rerank":
            rerank_depth = max(cfg.rerank_top_k, top_k)
            rerank_pool = _apply_cross_encoder(candidates[:rerank_depth], "unconditional_rerank")
            return rerank_pool[:top_k]

        if mode == "hybrid_adaptive":
            # Evaluate fusion confidence before paying Cross-Encoder CPU latency:
            # Skip reranking when top-1 has strong BM25+Dense top-3 consensus, clear margin, and top-5 agreement.
            top1 = candidates[0]
            top2_score = candidates[1].rrf_score or 0.0 if len(candidates) > 1 else 0.0
            top1_score = top1.rrf_score or 1e-9
            rel_margin = (top1_score - top2_score) / max(top1_score, 1e-9)

            bm25_top5 = {n for n, (rk, _, _) in bm25_hits.items() if rk <= 5}
            dense_top5 = {n for n, (rk, _, _) in dense_hits.items() if rk <= 5}
            overlap = len(bm25_top5 & dense_top5)
            top1_consensus = (
                top1.bm25_rank is not None
                and top1.bm25_rank <= 3
                and top1.dense_rank is not None
                and top1.dense_rank <= 3
            )

            if top1_consensus and rel_margin >= cfg.adaptive_rerank_margin_threshold and overlap >= cfg.adaptive_rerank_min_overlap:
                skip_reason = f"rrf_consensus_skip(margin={rel_margin:.3f},overlap={overlap})"
                for cand in candidates[:top_k]:
                    cand.reranker_invoked = False
                    cand.rerank_trigger_reason = skip_reason
                metrics_registry.record_stage("rerank_adaptive_skipped", 0.01)
                return candidates[:top_k]

            trigger_reason = f"adaptive_triggered(consensus={top1_consensus},margin={rel_margin:.3f},overlap={overlap})"
            adaptive_depth = max(cfg.adaptive_rerank_top_k, min(top_k, 10))
            reranked = _apply_cross_encoder(candidates[:adaptive_depth], trigger_reason)
            # Preserve tail candidates after adaptive_depth if top_k > adaptive_depth
            if top_k > len(reranked):
                reranked.extend(candidates[len(reranked) : top_k])
            return reranked[:top_k]

        return candidates[:top_k]


trial_retriever = HybridTrialRetriever()
