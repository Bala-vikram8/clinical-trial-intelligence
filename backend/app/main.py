from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from app.api.routes import api_router, health_router
from app.core.config import get_settings
from app.core.security import SlidingWindowRateLimiter
from app.core.telemetry import metrics_registry, setup_telemetry
from app.db.session import SessionLocal
from app.services.audit import record_audit_event

rate_limiter = SlidingWindowRateLimiter(requests_per_minute=get_settings().rate_limit_requests_per_minute)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    settings.validate_runtime_security()
    rate_limiter.configure(settings.rate_limit_requests_per_minute)
    setup_telemetry(settings)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "Independent Clinical Trial Matching & Pre-Screening Decision Support API. "
            "Not a Walgreens internal system; does not make autonomous clinical eligibility decisions."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def rate_limit_and_telemetry_middleware(request: Request, call_next):
        start = time.perf_counter()
        path = request.url.path
        if path.startswith("/api/"):
            client_host = request.client.host if request.client else "unknown"
            allowed, retry_after = rate_limiter.check(client_host)
            if not allowed:
                metrics_registry.record_error("rate_limit_429")
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "error": "rate_limit_exceeded",
                        "detail": "Too many requests; retry later.",
                        "status_code": 429,
                    },
                    headers={"Retry-After": str(retry_after)},
                )

        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        metrics_registry.record_request(response.status_code, elapsed_ms)
        response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.2f}"
        return response

    @app.exception_handler(HTTPException)
    async def structured_http_exception_handler(request: Request, exc: HTTPException):
        # Record unauthorized (401) and forbidden (403) access attempts into tamper-evident audit log
        if exc.status_code in {401, 403} and request.url.path.startswith("/api/"):
            actor_sub = getattr(request.state, "actor_subject", "anonymous")
            actor_role = getattr(request.state, "actor_role", "unauthenticated")
            try:
                with SessionLocal() as db:
                    record_audit_event(
                        db,
                        event_type="UNAUTHORIZED_ACCESS_ATTEMPT",
                        actor_subject=actor_sub,
                        actor_role=actor_role,
                        resource_type="http_endpoint",
                        resource_id=request.url.path,
                        http_method=request.method,
                        http_path=request.url.path,
                        status_code=exc.status_code,
                        outcome="DENIED",
                        details={"detail": str(exc.detail)},
                    )
                    db.commit()
            except Exception:
                # Never downgrade a 401/403 security rejection if audit DB also fails
                pass

        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": "http_error",
                "detail": str(exc.detail),
                "status_code": exc.status_code,
            },
            headers=exc.headers,
        )

    app.include_router(health_router)
    app.include_router(api_router)
    FastAPIInstrumentor.instrument_app(app)
    return app


app = create_app()
