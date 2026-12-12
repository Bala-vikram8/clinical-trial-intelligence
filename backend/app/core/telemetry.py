from __future__ import annotations

import math
import time
from collections import defaultdict, deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)

from app.core.config import Settings


@dataclass
class StageStats:
    stage: str
    count: int
    p50_ms: float
    p95_ms: float
    mean_ms: float
    max_ms: float


class MetricsRegistry:
    """Thread-safe OpenTelemetry-aligned latency and throughput tracker."""

    def __init__(self, max_samples: int = 2000) -> None:
        self._max_samples = max_samples
        self._latencies: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=self._max_samples))
        self._request_timestamps: deque[float] = deque(maxlen=10000)
        self._status_counts: dict[int, int] = defaultdict(int)
        self._error_counts: dict[str, int] = defaultdict(int)
        self._started_at = time.time()
        self._lock = Lock()

    def record_stage(self, stage: str, elapsed_ms: float) -> None:
        with self._lock:
            self._latencies[stage].append(float(elapsed_ms))

    def record_request(self, status_code: int, elapsed_ms: float) -> None:
        now = time.time()
        with self._lock:
            self._request_timestamps.append(now)
            self._status_counts[status_code] += 1
            self._latencies["http_request"].append(float(elapsed_ms))

    def record_error(self, error_key: str) -> None:
        with self._lock:
            self._error_counts[error_key] += 1

    @staticmethod
    def _percentile(sorted_vals: list[float], pct: float) -> float:
        if not sorted_vals:
            return 0.0
        idx = (len(sorted_vals) - 1) * pct
        low = math.floor(idx)
        high = math.ceil(idx)
        if low == high:
            return round(sorted_vals[int(idx)], 3)
        weight = idx - low
        return round(sorted_vals[low] * (1.0 - weight) + sorted_vals[high] * weight, 3)

    def summary(self) -> dict:
        now = time.time()
        with self._lock:
            stages = []
            for name, samples in sorted(self._latencies.items()):
                vals = sorted(samples)
                if not vals:
                    continue
                stages.append(
                    {
                        "stage": name,
                        "count": len(vals),
                        "p50_ms": self._percentile(vals, 0.50),
                        "p95_ms": self._percentile(vals, 0.95),
                        "mean_ms": round(sum(vals) / len(vals), 3),
                        "max_ms": round(max(vals), 3),
                    }
                )
            recent_60s = sum(1 for ts in self._request_timestamps if ts >= now - 60.0)
            uptime_s = max(1.0, now - self._started_at)
            total_reqs = sum(self._status_counts.values())
            return {
                "uptime_seconds": round(uptime_s, 1),
                "total_requests": total_reqs,
                "requests_per_minute_recent": recent_60s,
                "avg_rps_since_boot": round(total_reqs / uptime_s, 3),
                "status_counts": dict(sorted(self._status_counts.items())),
                "error_counts": dict(sorted(self._error_counts.items())),
                "stages": stages,
            }


metrics_registry = MetricsRegistry()


def setup_telemetry(settings: Settings) -> trace.Tracer:
    resource = Resource.create({"service.name": settings.otel_service_name})
    provider = TracerProvider(resource=resource)
    if settings.otel_exporter_otlp_endpoint:
        exporter = OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint)
        provider.add_span_processor(BatchSpanProcessor(exporter))
    elif settings.otel_enable_console_export:
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    return trace.get_tracer(settings.otel_service_name)


@contextmanager
def traced_stage(tracer: trace.Tracer, stage_name: str, attributes: dict | None = None) -> Iterator[None]:
    start = time.perf_counter()
    with tracer.start_as_current_span(stage_name) as span:
        if attributes:
            for k, v in attributes.items():
                span.set_attribute(k, str(v))
        try:
            yield
        finally:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            span.set_attribute("latency_ms", round(elapsed_ms, 3))
            metrics_registry.record_stage(stage_name, elapsed_ms)
