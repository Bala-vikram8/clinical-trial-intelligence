from __future__ import annotations

import hashlib
import hmac
import html
import re
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from threading import Lock

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings


class Role(StrEnum):
    COORDINATOR = "coordinator"
    CLINICIAN_REVIEWER = "clinician_reviewer"
    AUDITOR = "auditor"
    ADMIN = "admin"


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    subject: str
    role: Role
    auth_provider: str
    display_name: str


@dataclass(frozen=True)
class DevPersonaAccount:
    username: str
    subject: str
    role: Role
    display_name: str
    password_sha256: str


def _sha256_hex(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


# Server-bound development/demo persona directory (active ONLY when APP_ENV!=production & ENABLE_DEV_AUTH=true).
# Roles are bound server-side per authenticated account; callers can never self-assign elevated roles.
DEV_PERSONA_DIRECTORY: dict[str, DevPersonaAccount] = {
    "coord.miller@demo.local": DevPersonaAccount(
        username="coord.miller@demo.local",
        subject="coord.miller@demo.local",
        role=Role.COORDINATOR,
        display_name="Coordinator Miller (Dev Demo)",
        password_sha256=_sha256_hex("coord-demo-2026!"),
    ),
    "dr.patel@demo.local": DevPersonaAccount(
        username="dr.patel@demo.local",
        subject="dr.patel@demo.local",
        role=Role.CLINICIAN_REVIEWER,
        display_name="Dr. Patel, MD (Dev Reviewer)",
        password_sha256=_sha256_hex("reviewer-demo-2026!"),
    ),
    "audit.jones@demo.local": DevPersonaAccount(
        username="audit.jones@demo.local",
        subject="audit.jones@demo.local",
        role=Role.AUDITOR,
        display_name="Auditor Jones (Dev Read-Only)",
        password_sha256=_sha256_hex("auditor-demo-2026!"),
    ),
    "admin.ops@demo.local": DevPersonaAccount(
        username="admin.ops@demo.local",
        subject="admin.ops@demo.local",
        role=Role.ADMIN,
        display_name="Ops Admin (Dev Admin)",
        password_sha256=_sha256_hex("admin-demo-2026!"),
    ),
}


def authenticate_dev_persona(
    *,
    username: str,
    password: str,
    settings: Settings,
    requested_role: Role | None = None,
) -> AuthenticatedPrincipal:
    """Authenticate a development-only demo persona with server-bound RBAC role enforcement."""
    if not settings.dev_auth_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Development authentication is disabled in this environment. "
                "Use Microsoft Entra ID OIDC bearer tokens."
            ),
        )

    persona = DEV_PERSONA_DIRECTORY.get(username.strip().lower())
    if persona is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid development persona credentials.",
        )

    presented_hash = _sha256_hex(password)
    if not hmac.compare_digest(presented_hash, persona.password_sha256):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid development persona credentials.",
        )

    if requested_role is not None and requested_role != persona.role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Role self-assignment denied: persona '{persona.subject}' is bound to role "
                f"'{persona.role.value}' and cannot request '{requested_role.value}'."
            ),
        )

    return AuthenticatedPrincipal(
        subject=persona.subject,
        role=persona.role,
        auth_provider="dev_local_jwt",
        display_name=persona.display_name,
    )


bearer_scheme = HTTPBearer(auto_error=False)

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SCRIPT_STYLE_RE = re.compile(r"<\s*(script|style|iframe|object)[^>]*>.*?<\s*/\s*\1\s*>", re.IGNORECASE | re.DOTALL)
# Match actual HTML tags only (</?letter...>) so clinical math inequalities like "<18" or "< 35" are preserved
_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")
_PROMPT_INJECTION_RE = re.compile(
    r"(?i)(ignore\s+(all\s+)?previous\s+instructions|system\s*:|assistant\s*:|<\s*\|im_start\|>)"
)


def sanitize_untrusted_text(raw: str | None, max_len: int = 20000) -> str:
    """Sanitize untrusted external protocol text before storage, indexing, or LLM context placement."""
    if not raw:
        return ""
    cleaned = html.unescape(raw)
    cleaned = _SCRIPT_STYLE_RE.sub(" ", cleaned)
    cleaned = _HTML_TAG_RE.sub(" ", cleaned)
    cleaned = _CONTROL_CHAR_RE.sub("", cleaned)
    # Neutralize prompt-injection control tokens without deleting genuine clinical content
    cleaned = _PROMPT_INJECTION_RE.sub("[UNTRUSTED_TEXT_REDACTED]", cleaned)
    cleaned = re.sub(r"\r\n|\r", "\n", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()[:max_len]


def issue_local_jwt(
    subject: str,
    role: Role,
    display_name: str | None = None,
    settings: Settings | None = None,
) -> tuple[str, datetime]:
    cfg = settings or get_settings()
    if cfg.is_production or cfg.auth_mode != "local_jwt":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local JWT issuance is forbidden in production or entra_id authentication mode.",
        )
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=cfg.jwt_expire_minutes)
    payload = {
        "sub": subject,
        "role": role.value,
        "roles": [role.value],
        "name": display_name or subject,
        "iss": "clinical-trial-intelligence-local",
        "aud": "clinical-trial-intelligence-api",
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, cfg.jwt_secret_key, algorithm="HS256")
    return token, expires_at


def _map_entra_role(roles_claim: list[str] | str | None) -> Role:
    if isinstance(roles_claim, str):
        candidates = [roles_claim]
    elif isinstance(roles_claim, list):
        candidates = [str(r) for r in roles_claim]
    else:
        candidates = []

    normalized = {c.lower().strip() for c in candidates}
    if "admin" in normalized or "cti.admin" in normalized:
        return Role.ADMIN
    if "clinician_reviewer" in normalized or "cti.reviewer" in normalized:
        return Role.CLINICIAN_REVIEWER
    if "auditor" in normalized or "cti.auditor" in normalized:
        return Role.AUDITOR
    if "coordinator" in normalized or "cti.coordinator" in normalized:
        return Role.COORDINATOR
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Token lacks an authorized clinical-trial-intelligence RBAC role.",
    )


def decode_bearer_token(token: str, settings: Settings) -> AuthenticatedPrincipal:
    try:
        if settings.auth_mode == "entra_id":
            if not settings.entra_jwks_uri or not settings.entra_issuer or not settings.entra_client_id:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Entra ID authentication configured without JWKS/issuer/client_id.",
                )
            jwk_client = jwt.PyJWKClient(settings.entra_jwks_uri)
            signing_key = jwk_client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=settings.entra_client_id,
                issuer=settings.entra_issuer,
                options={"require": ["exp", "iat", "iss", "aud"]},
            )
            role = _map_entra_role(payload.get("roles") or payload.get("role"))
            return AuthenticatedPrincipal(
                subject=str(payload.get("oid") or payload.get("sub") or "unknown"),
                role=role,
                auth_provider="entra_id",
                display_name=str(payload.get("name") or payload.get("preferred_username") or "Entra User"),
            )

        if settings.is_production:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Local JWT authentication cannot be used in production.",
            )

        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=["HS256"],
            audience="clinical-trial-intelligence-api",
            issuer="clinical-trial-intelligence-local",
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
        role_raw = payload.get("role") or (payload.get("roles") or [None])[0]
        try:
            role = Role(str(role_raw))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid RBAC role claim in token.",
            ) from exc
        return AuthenticatedPrincipal(
            subject=str(payload["sub"]),
            role=role,
            auth_provider="dev_local_jwt",
            display_name=str(payload.get("name") or payload["sub"]),
        )
    except HTTPException:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication token expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication token.") from exc


def get_current_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedPrincipal:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    principal = decode_bearer_token(credentials.credentials, settings)
    request.state.actor_subject = principal.subject
    request.state.actor_role = principal.role.value
    return principal


def require_roles(*allowed_roles: Role) -> Callable[..., AuthenticatedPrincipal]:
    allowed_set = set(allowed_roles)

    def _dependency(
        principal: AuthenticatedPrincipal = Depends(get_current_principal),
    ) -> AuthenticatedPrincipal:
        if principal.role not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Role '{principal.role.value}' is not authorized for this action. "
                    f"Required: {sorted(r.value for r in allowed_set)}."
                ),
            )
        return principal

    return _dependency


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-client sliding window rate limiter (60-second window)."""

    def __init__(self, requests_per_minute: int = 120) -> None:
        self.requests_per_minute = max(1, requests_per_minute)
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def configure(self, requests_per_minute: int) -> None:
        with self._lock:
            self.requests_per_minute = max(1, requests_per_minute)
            self._buckets.clear()

    def check(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - 60.0
        with self._lock:
            q = self._buckets[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.requests_per_minute:
                retry_after = max(1, int(60.0 - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0
