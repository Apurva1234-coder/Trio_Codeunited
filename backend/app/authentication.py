from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

from fastapi import Depends, Header, HTTPException, Request
from pwdlib import PasswordHash
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import AuthSession, ProjectMembership, User
from app.security import SESSION_COOKIE, check_origin

PASSWORD_HASHER = PasswordHash.recommended()
SESSION_LIFETIME = timedelta(hours=12)


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    return PASSWORD_HASHER.verify(password, encoded)


def issue_session(
    db: Session, user: User, lifetime: timedelta = SESSION_LIFETIME
) -> str:
    now = datetime.now(UTC)
    db.execute(
        delete(AuthSession).where(
            or_(AuthSession.expires_at < now, AuthSession.revoked_at.is_not(None))
        )
    )
    token = token_urlsafe(32)
    db.add(
        AuthSession(
            user_id=user.id,
            token_hash=sha256(token.encode()).hexdigest(),
            expires_at=now + lifetime,
        )
    )
    return token


def get_current_user(
    authorization: str | None = Header(default=None), db: Session = Depends(get_db),
    request: Request = None,
) -> User:
    if not authorization and request is not None and request.cookies.get(SESSION_COOKIE):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            check_origin(request)
        authorization = "Bearer " + request.cookies[SESSION_COOKIE]
    if not authorization:
        settings = get_settings()
        if settings.local_auth_bypass and settings.app_env.casefold() == "development":
            # In explicit local mode, reuse the first existing account so previously
            # created projects remain visible without an interactive sign-in.
            user = db.scalar(select(User).order_by(User.created_at, User.id).limit(1))
            if user:
                return user
            user = User(email="local@briefready.test", password_hash="local-auth-disabled")
            db.add(user)
            db.commit()
            db.refresh(user)
            return user
        raise HTTPException(401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Your session is invalid or expired.")
    token = authorization.removeprefix("Bearer ").strip()
    if not token or len(token) > 256:
        raise HTTPException(401, "Your session is invalid or expired.")
    token_hash = sha256(token.encode()).hexdigest()
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))
    if not session or session.revoked_at:
        raise HTTPException(401, "Your session is invalid or expired.")
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        raise HTTPException(401, "Your session is invalid or expired.")
    user = db.get(User, session.user_id)
    if not user:
        raise HTTPException(401, "Your session is invalid or expired.")
    return user


def require_project_membership(
    db: Session, project_id: str, user: User, *, write: bool = False
) -> ProjectMembership:
    membership = db.scalar(
        select(ProjectMembership).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user.id,
        )
    )
    if membership is None:
        raise HTTPException(404, "Project not found.")
    if write and membership.role == "viewer":
        raise HTTPException(403, "You have read-only access to this project.")
    return membership
