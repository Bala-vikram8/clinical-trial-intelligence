from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable
from threading import Lock
from typing import Any

import numpy as np

from app.core.config import Settings, get_settings
from app.core.telemetry import metrics_registry


class EmbeddingServiceUnavailableError(RuntimeError):
    """Raised when required embedding or reranking service is unavailable (fail closed)."""


class EmbeddingAndRerankService:
    """Asymmetric MedCPT query/article encoder and transformer cross-encoder reranker.

    Supports `medcpt` (real HuggingFace MedCPT encoders + CrossEncoder) and `deterministic_test`
    (lightweight hashed trigram projection for isolated unit tests).
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._query_tokenizer: Any = None
        self._query_model: Any = None
        self._article_tokenizer: Any = None
        self._article_model: Any = None
        self._cross_encoder: Any = None
        self._loaded_provider: str | None = None

    def _ensure_loaded(self, settings: Settings, need_query: bool = False, need_article: bool = False, need_rerank: bool = False) -> None:
        if settings.simulate_embedding_failure:
            metrics_registry.record_error("embedding_service_unavailable")
            raise EmbeddingServiceUnavailableError("Simulated embedding service failure active.")

        provider = settings.embedding_provider
        if provider == "deterministic_test":
            self._loaded_provider = "deterministic_test"
            return

        with self._lock:
            try:
                from transformers import AutoModel, AutoTokenizer

                if need_query and self._query_model is None:
                    self._query_tokenizer = AutoTokenizer.from_pretrained(settings.medcpt_query_model)
                    self._query_model = AutoModel.from_pretrained(settings.medcpt_query_model)
                    self._query_model.eval()

                if need_article and self._article_model is None:
                    self._article_tokenizer = AutoTokenizer.from_pretrained(settings.medcpt_article_model)
                    self._article_model = AutoModel.from_pretrained(settings.medcpt_article_model)
                    self._article_model.eval()

                if need_rerank and self._cross_encoder is None:
                    from sentence_transformers import CrossEncoder

                    self._cross_encoder = CrossEncoder(settings.cross_encoder_model, max_length=512)

                self._loaded_provider = "medcpt"
            except Exception as exc:
                metrics_registry.record_error("embedding_model_load_failed")
                raise EmbeddingServiceUnavailableError(
                    f"Failed to load MedCPT/CrossEncoder models: {exc}"
                ) from exc

    @staticmethod
    def _deterministic_vector(text: str, dim: int = 768) -> list[float]:
        vec = np.zeros(dim, dtype=np.float32)
        tokens = re.findall(r"[a-z0-9_]+", text.lower())
        if not tokens:
            vec[0] = 1.0
            return vec.tolist()
        for tok in tokens:
            h = int(hashlib.sha256(tok.encode("utf-8")).hexdigest(), 16)
            idx = h % dim
            sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
            vec[idx] += sign
            # Add character trigrams for synonym robustness in test mode
            if len(tok) >= 4:
                for i in range(len(tok) - 2):
                    tri = tok[i : i + 3]
                    th = int(hashlib.md5(tri.encode("utf-8")).hexdigest(), 16)
                    vec[th % dim] += 0.35
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec.tolist()

    def _encode_medcpt(self, texts: list[str], is_query: bool, batch_size: int = 32) -> list[list[float]]:
        import torch

        tokenizer = self._query_tokenizer if is_query else self._article_tokenizer
        model = self._query_model if is_query else self._article_model
        assert tokenizer is not None and model is not None

        all_vecs: list[list[float]] = []
        with torch.no_grad():
            for start in range(0, len(texts), batch_size):
                batch = texts[start : start + batch_size]
                encoded = tokenizer(
                    batch,
                    truncation=True,
                    padding=True,
                    max_length=384 if not is_query else 256,
                    return_tensors="pt",
                )
                outputs = model(**encoded)
                # MedCPT uses CLS pooling (index 0) followed by L2 normalization
                cls_embeds = outputs.last_hidden_state[:, 0, :]
                cls_embeds = torch.nn.functional.normalize(cls_embeds, p=2, dim=1)
                batch_vecs: list[list[float]] = cls_embeds.detach().cpu().tolist()
                all_vecs.extend(batch_vecs)
        return all_vecs

    def embed_queries(self, texts: Iterable[str], settings: Settings | None = None) -> list[list[float]]:
        cfg = settings or get_settings()
        text_list = list(texts)
        if not text_list:
            return []
        try:
            self._ensure_loaded(cfg, need_query=True)
            if cfg.embedding_provider == "deterministic_test":
                return [self._deterministic_vector(t, cfg.embedding_dimension) for t in text_list]
            return self._encode_medcpt(text_list, is_query=True)
        except EmbeddingServiceUnavailableError:
            raise
        except Exception as exc:
            metrics_registry.record_error("embedding_inference_failed")
            raise EmbeddingServiceUnavailableError(f"Query embedding inference failed: {exc}") from exc

    def embed_articles(self, texts: Iterable[str], settings: Settings | None = None) -> list[list[float]]:
        cfg = settings or get_settings()
        text_list = list(texts)
        if not text_list:
            return []
        try:
            self._ensure_loaded(cfg, need_article=True)
            if cfg.embedding_provider == "deterministic_test":
                return [self._deterministic_vector(t, cfg.embedding_dimension) for t in text_list]
            return self._encode_medcpt(text_list, is_query=False)
        except EmbeddingServiceUnavailableError:
            raise
        except Exception as exc:
            metrics_registry.record_error("embedding_inference_failed")
            raise EmbeddingServiceUnavailableError(f"Article embedding inference failed: {exc}") from exc

    def rerank(
        self,
        query: str,
        passages: list[str],
        settings: Settings | None = None,
    ) -> list[float]:
        cfg = settings or get_settings()
        if not passages:
            return []
        try:
            self._ensure_loaded(cfg, need_rerank=True)
            if cfg.embedding_provider == "deterministic_test":
                q_tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
                scores = []
                for p in passages:
                    p_tokens = set(re.findall(r"[a-z0-9]+", p.lower()))
                    overlap = len(q_tokens & p_tokens)
                    denom = math.sqrt(max(1, len(q_tokens) * len(p_tokens)))
                    scores.append(round(overlap / denom, 6))
                return scores

            assert self._cross_encoder is not None
            pairs = [(query, p) for p in passages]
            raw_scores = self._cross_encoder.predict(pairs, batch_size=16, show_progress_bar=False)
            return [float(s) for s in raw_scores]
        except EmbeddingServiceUnavailableError:
            raise
        except Exception as exc:
            metrics_registry.record_error("rerank_inference_failed")
            raise EmbeddingServiceUnavailableError(f"Cross-encoder reranking failed: {exc}") from exc

    def is_healthy(self, settings: Settings | None = None) -> tuple[bool, str]:
        cfg = settings or get_settings()
        if cfg.simulate_embedding_failure:
            return False, "simulated_failure"
        if cfg.embedding_provider == "deterministic_test":
            return True, "deterministic_test"
        try:
            self._ensure_loaded(cfg, need_query=True, need_article=True, need_rerank=True)
            return True, f"medcpt_ready:{cfg.medcpt_query_model}"
        except Exception as exc:
            return False, str(exc)


embedding_service = EmbeddingAndRerankService()
