import hmac
import hashlib
import time
from uuid import UUID
from typing import Optional
import httpx
from fastapi import Request, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from jose.backends.cryptography_backend import CryptographyECKey
from app.core.config import settings
import structlog

logger = structlog.get_logger()

bearer_scheme = HTTPBearer(auto_error=False)


# ── Token payload ────────────────────────────────────────────────────────

class AuthenticatedCandidate:
    """Injected into every route handler that requires auth."""
    def __init__(self, candidate_id: UUID, supabase_uid: str, email: str):
        self.candidate_id = candidate_id
        self.supabase_uid = supabase_uid
        self.email = email


class InternalService:
    """Injected into routes that accept Celery worker callbacks."""
    pass


# ── JWKS cache (Supabase signs tokens with ES256 via rotating keys) ──────

_jwks_cache: dict = {"keys": None, "fetched_at": 0}
_JWKS_TTL_SECONDS = 3600


def _get_jwks() -> dict:
    """Fetch and cache Supabase's JWKS (public signing keys)."""
    now = time.time()
    if _jwks_cache["keys"] is not None and (now - _jwks_cache["fetched_at"]) < _JWKS_TTL_SECONDS:
        return _jwks_cache["keys"]

    jwks_url = f"{settings.supabase_url}/auth/v1/.well-known/jwks.json"
    try:
        resp = httpx.get(jwks_url, timeout=5.0)
        resp.raise_for_status()
        keys = resp.json()
        _jwks_cache["keys"] = keys
        _jwks_cache["fetched_at"] = now
        return keys
    except Exception as e:
        logger.error("jwks_fetch_failed", error=str(e))
        if _jwks_cache["keys"] is not None:
            return _jwks_cache["keys"]  # serve stale cache rather than fail hard
        raise HTTPException(status_code=503, detail="Auth service temporarily unavailable")


def _decode_supabase_jwt(token: str) -> dict:
    """
    Validate Supabase-issued JWT signed with ES256 using the project's
    rotating JWKS (JSON Web Key Set) rather than a static shared secret.
    """
    try:
        unverified_header = jwt.get_unverified_header(token)
        kid = unverified_header.get("kid")
        alg = unverified_header.get("alg", "ES256")

        jwks = _get_jwks()
        matching_key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)

        if not matching_key:
            # Key rotated since last cache — force refresh once
            _jwks_cache["keys"] = None
            jwks = _get_jwks()
            matching_key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)

        if not matching_key:
            logger.warning("jwt_decode_failed", error="No matching JWKS key found")
            raise HTTPException(status_code=401, detail="Invalid or expired token")

        payload = jwt.decode(
            token,
            matching_key,
            algorithms=[alg],
            options={"verify_aud": False},
        )
        return payload
    except HTTPException:
        raise
    except JWTError as e:
        logger.warning("jwt_decode_failed", error=str(e))
        raise HTTPException(status_code=401, detail="Invalid or expired token")


# ── Primary auth dependency ───────────────────────────────────────────────

async def get_current_candidate(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> AuthenticatedCandidate:
    """
    Validates JWT and returns the authenticated candidate.
    Used by all candidate-facing endpoints.

    Flow:
    1. Extract Bearer token from Authorization header
    2. Decode and validate Supabase JWT via JWKS
    3. Look up candidate_id from supabase_uid in DB
    4. Return AuthenticatedCandidate

    Raises 401 if token missing, invalid, or expired.
    Raises 403 if candidate account does not exist or is deleted.
    """
    if not credentials:
        raise HTTPException(
            status_code=401,
            detail="Authorization header required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials

    # Internal service key — short-circuit for Celery callbacks
    if token == settings.internal_service_key:
        raise HTTPException(
            status_code=403,
            detail="Use /internal endpoints for service-to-service calls",
        )

    payload = _decode_supabase_jwt(token)
    supabase_uid = payload.get("sub")
    email = payload.get("email", "")

    if not supabase_uid:
        raise HTTPException(status_code=401, detail="Invalid token payload")

    # Lazy import to avoid circular deps
    from app.services.candidate_service import get_candidate_by_supabase_uid
    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        candidate = await get_candidate_by_supabase_uid(db, supabase_uid)

    if not candidate:
        raise HTTPException(
            status_code=403,
            detail="Candidate account not found. Please complete registration.",
        )

    if candidate.data_deletion_requested_at:
        raise HTTPException(
            status_code=403,
            detail="This account has been scheduled for deletion.",
        )

    logger.info(
        "auth_success",
        candidate_id=str(candidate.id),
        supabase_uid=supabase_uid,
        path=request.url.path,
    )

    return AuthenticatedCandidate(
        candidate_id=candidate.id,
        supabase_uid=supabase_uid,
        email=email,
    )


# ── Internal service auth ─────────────────────────────────────────────────

async def get_internal_service(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> InternalService:
    """
    Validates internal service key used by Celery workers
    when calling back into the API (e.g. updating application status).
    """
    if not credentials:
        raise HTTPException(status_code=401, detail="Service key required")

    if not hmac.compare_digest(
        credentials.credentials.encode(),
        settings.internal_service_key.encode(),
    ):
        logger.warning("internal_auth_failed", provided_key_prefix=credentials.credentials[:8])
        raise HTTPException(status_code=401, detail="Invalid service key")

    return InternalService()


# ── WhatsApp webhook signature verification ───────────────────────────────

def verify_waba_signature(request_body: bytes, signature_header: str) -> bool:
    """
    Verifies Meta's X-Hub-Signature-256 header on inbound WABA webhooks.
    Called in the webhook endpoint before processing any payload.
    """
    if not signature_header or not signature_header.startswith("sha256="):
        return False

    expected = hmac.new(
        settings.waba_app_secret.encode(),
        request_body,
        hashlib.sha256,
    ).hexdigest()

    received = signature_header[7:]  # strip "sha256="
    return hmac.compare_digest(expected, received)


# ── Optional auth (for public + authenticated endpoints) ─────────────────

async def get_optional_candidate(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Optional[AuthenticatedCandidate]:
    """
    Returns candidate if authenticated, None if not.
    Used for endpoints accessible both publicly and with auth
    (e.g. job listing preview).
    """
    if not credentials:
        return None
    try:
        return await get_current_candidate(request, credentials)
    except HTTPException:
        return None


# ── Verified Supabase user (no candidate record required yet) ────────────

class VerifiedSupabaseUser:
    """
    Represents a successfully authenticated Supabase user who may not
    yet have a candidate row in our DB. Used only by /account/register.
    """
    def __init__(self, supabase_uid: str, email: str):
        self.supabase_uid = supabase_uid
        self.email = email


async def get_verified_supabase_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> VerifiedSupabaseUser:
    """
    Validates the Supabase JWT signature only — does NOT require an
    existing candidate row. Used solely for the registration endpoint,
    where the candidate row is what's about to be created.
    """
    if not credentials:
        raise HTTPException(
            status_code=401,
            detail="Authorization header required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = _decode_supabase_jwt(credentials.credentials)
    supabase_uid = payload.get("sub")
    email = payload.get("email", "")

    if not supabase_uid:
        raise HTTPException(status_code=401, detail="Invalid token payload")

    return VerifiedSupabaseUser(supabase_uid=supabase_uid, email=email)
