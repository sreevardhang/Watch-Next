import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from models import User, UserSession


SESSION_COOKIE = "watch_next_session"
SESSION_DURATION = timedelta(days=30)
PASSWORD_ITERATIONS = 600_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS,
    )
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${password_hash.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations, salt_hex, hash_hex = stored_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        iteration_count = int(iterations)
        if not 100_000 <= iteration_count <= PASSWORD_ITERATIONS:
            return False
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            iteration_count,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def current_user(request: Request, session: Session) -> User | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    user_session = session.scalar(
        select(UserSession).where(UserSession.token_hash == token_hash)
    )
    if user_session is None:
        return None

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if user_session.expires_at <= now:
        session.delete(user_session)
        session.commit()
        return None
    return session.get(User, user_session.user_id)


def issue_session(user: User, session: Session, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + SESSION_DURATION
    session.add(
        UserSession(
            token_hash=token_hash,
            user_id=user.id,
            expires_at=expires_at,
        )
    )
    session.commit()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_DURATION.total_seconds()),
        httponly=True,
        secure=os.getenv("COOKIE_SECURE", "").lower() in {"1", "true", "yes"},
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        httponly=True,
        secure=os.getenv("COOKIE_SECURE", "").lower() in {"1", "true", "yes"},
        samesite="lax",
        path="/",
    )


def require_user(user: User | None) -> User:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in to save your library.",
        )
    return user
