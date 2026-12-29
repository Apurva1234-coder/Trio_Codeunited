"""Security controls around request processing. No client content is logged."""
import hmac
import ipaddress
import os
import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from fastapi import HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.config import get_settings
from app.database import SessionLocal
from app.models import AuthSession, ProcessingConsent, ProcessingLease, SecurityCounter

SESSION_COOKIE = "briefready_session"
CONSENT_VERSION = "2026-12-v1"


def fingerprint(value: str) -> str:
    key = get_settings().security_hash_key
    if key:
        return hmac.new(key.encode(), value.encode(), sha256).hexdigest()
    return sha256(value.encode()).hexdigest()  # local development only


def cookie_secure() -> bool:
    return get_settings().app_env.casefold() == "production"


def set_session_cookie(response: Response, token: str, seconds: int):
    response.set_cookie(SESSION_COOKIE, token, max_age=seconds, httponly=True,
                        secure=cookie_secure(), samesite="strict", path="/")


def check_origin(request: Request):
    settings = get_settings()
    allowed = {settings.frontend_url.rstrip("/")}
    if settings.app_env.casefold() == "development":
        allowed.update({"http://localhost:3000", "http://127.0.0.1:3000"})
    if request.headers.get("origin", "").rstrip("/") not in allowed:
        raise HTTPException(403, "This request must come from the BriefReady workspace.")


def client_address(request: Request) -> str:
    # Vercel overwrites this header at its edge. Other hosts use the socket peer.
    raw = request.headers.get("x-vercel-forwarded-for", "").split(",")[0].strip() if os.getenv("VERCEL") == "1" else ""
    raw = raw or (request.client.host if request.client else "unknown")
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        return "unknown"


def _insert(db, model):
    return pg_insert(model) if db.bind.dialect.name == "postgresql" else sqlite_insert(model)


def consume_limit(name: str, subject: str):
    settings = get_settings()
    limit = settings.security_rate_limits.get(name, 0)
    if limit <= 0:
        raise HTTPException(503, "This service is temporarily unavailable.")
    now = datetime.now(UTC)
    window = settings.security_rate_window_seconds
    start = int(now.timestamp()) // window
    expires = datetime.fromtimestamp((start + 1) * window, UTC)
    key = fingerprint(f"rate:{name}:{start}:{subject}")
    with SessionLocal.begin() as db:
        stmt = _insert(db, SecurityCounter).values(key=key, count=1, expires_at=expires)
        stmt = stmt.on_conflict_do_update(index_elements=[SecurityCounter.key],
            set_={"count": SecurityCounter.count + 1},
            where=SecurityCounter.count < limit).returning(SecurityCounter.count)
        count = db.scalar(stmt)
        if count is None:
            retry = max(1, int((expires - now).total_seconds()) + 1)
            raise HTTPException(429, "Too many requests. Please wait before retrying.",
                                headers={"Retry-After": str(retry)})


def reserve_upload_bytes(user_id: str, size: int):
    """Atomic daily byte budget, shared across instances."""
    settings = get_settings()
    limit = settings.security_upload_daily_bytes
    if size <= 0 or size > limit:
        raise HTTPException(413, "This upload exceeds the daily upload allowance.")
    now = datetime.now(UTC)
    day = int(now.timestamp()) // 86400
    expires = datetime.fromtimestamp((day + 1) * 86400, UTC)
    key = fingerprint(f"upload-bytes:{day}:{user_id}")
    with SessionLocal.begin() as db:
        stmt = _insert(db, SecurityCounter).values(key=key, count=size, expires_at=expires)
        stmt = stmt.on_conflict_do_update(index_elements=[SecurityCounter.key],
            set_={"count": SecurityCounter.count + size},
            where=SecurityCounter.count <= limit - size).returning(SecurityCounter.count)
        if db.scalar(stmt) is None:
            raise HTTPException(429, "Daily upload allowance reached. Please try tomorrow.",
                                headers={"Retry-After": str(max(1, int((expires - now).total_seconds())))})


def acquire_upload_slot(user_id: str):
    for index in range(get_settings().security_upload_concurrency):
        try:
            return acquire_lease(f"upload:{user_id}:{index}", seconds=3600)
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
    raise HTTPException(429, "Your media processing slots are busy. Please retry shortly.",
                        headers={"Retry-After": "30"})


def request_actor(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    token = auth[7:].strip() if auth.startswith("Bearer ") else request.cookies.get(SESSION_COOKIE, "")
    if not token or len(token) > 256:
        return None
    with SessionLocal() as db:
        session = db.scalar(select(AuthSession).where(AuthSession.token_hash == sha256(token.encode()).hexdigest()))
        if not session or session.revoked_at:
            return None
        expires = session.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        return session.user_id if expires > datetime.now(UTC) else None


def record_consent(actor: str, scope: str):
    with SessionLocal.begin() as db:
        db.add(ProcessingConsent(actor_key=fingerprint(actor), scope_key=fingerprint(scope),
                                 notice_version=CONSENT_VERSION))


def acquire_lease(scope: str, seconds: int = 600):
    key, owner = fingerprint("lease:" + scope), str(uuid4())
    now = datetime.now(UTC)
    with SessionLocal.begin() as db:
        stmt = _insert(db, ProcessingLease).values(key=key, owner=owner, expires_at=now + timedelta(seconds=seconds))
        stmt = stmt.on_conflict_do_update(index_elements=[ProcessingLease.key],
            set_={"owner": owner, "expires_at": now + timedelta(seconds=seconds)},
            where=ProcessingLease.expires_at <= now).returning(ProcessingLease.owner)
        if db.scalar(stmt) != owner:
            raise HTTPException(409, "This operation is already running. Please wait for it to finish.")
    return key, owner


def release_lease(lease):
    if lease:
        with SessionLocal.begin() as db:
            db.execute(delete(ProcessingLease).where(ProcessingLease.key == lease[0],
                                                     ProcessingLease.owner == lease[1]))


def guard_request(request: Request):
    path, method = request.url.path, request.method
    if not path.startswith("/api/v1/"):
        return None
    ip = client_address(request)
    actor = request_actor(request)
    public = re.match(r"/api/v1/public/questionnaires/([^/]+)", path)
    upload = bool(re.search(r"/projects/[^/]+/uploads(?:/|$)", path))
    analysis = bool(re.search(r"/projects/[^/]+/(?:analyses|sources/[^/]+/retry-discovery)(?:$)", path))
    language = request.query_params.get("language_code")
    # These GET endpoints can fall back to the share's preferred language.
    translation = bool(public and (language not in {None, "en"} or (
        language is None and method == "GET" and path.rstrip("/").endswith(
            (public.group(1), "/adaptive-session"))
    )))
    if path == "/api/v1/auth/guest":
        consume_limit("guest_ip", ip)
    elif path in {"/api/v1/auth/login", "/api/v1/auth/register"}:
        consume_limit("auth_ip", ip)
    if analysis:
        consume_limit("analysis_ip", ip)
        if actor:
            consume_limit("analysis_user", actor)
    if upload and method != "GET":
        consume_limit("upload_ip", ip)
        if actor:
            consume_limit("upload_user", actor)
    if public:
        consume_limit("public_ip", ip)
        consume_limit("public_link", public.group(1))
    if translation:
        consume_limit("translation_ip", ip)
        if actor:
            consume_limit("translation_user", actor)
    ai = (analysis or upload and method != "GET" or translation or
          bool(public and (path.endswith(("/check", "/submit", "/responses", "/answers", "/reference-image")))))
    if ai:
        if request.headers.get("x-briefready-ai-consent") != CONSENT_VERSION:
            raise HTTPException(422, "Please acknowledge the AI processing notice before continuing.")
        record_consent(actor or ("link:" + public.group(1) if public else "ip:" + ip), path)
    if analysis and method == "POST":
        project = re.search(r"/projects/([^/]+)/", path).group(1)
        return acquire_lease("analysis:" + project)
    return None
