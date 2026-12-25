"""Passwords, tokens and "who is calling?".

Only hashes are stored: bcrypt for passwords, sha256 for tokens. A token is long and random,
so a fast hash is enough. A password is guessable, so it gets the slow bcrypt hash.
"""
import hashlib
import secrets
from datetime import timedelta

import bcrypt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import AppError
from app.models import Token, User, now_utc

TOKEN_LIFETIME = timedelta(days=30)
MAX_PASSWORD_BYTES = 72  # bcrypt ignores or rejects anything longer


def hash_password(password: str) -> str:
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        raise AppError("INVALID_INPUT", "password: must be at most 72 bytes")
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def check_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:  # e.g. password too long
        return False


# Used when the email does not exist, so a wrong email takes as long as a wrong password.
DUMMY_HASH = hash_password("not-a-real-password")


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


def create_token(session: Session, user_id: int) -> str:
    """Make a new token for the user. The raw token is returned once and never stored."""
    raw_token = secrets.token_urlsafe(32)
    session.add(Token(token_hash=hash_token(raw_token), user_id=user_id, expires_at=now_utc() + TOKEN_LIFETIME))
    session.commit()
    return raw_token


def user_from_token(session: Session, raw_token: str) -> User | None:
    """The one token lookup. The REST API and (later) the MCP server both call this."""
    if not raw_token:
        return None
    return session.scalar(
        select(User)
        .join(Token, Token.user_id == User.id)
        .where(Token.token_hash == hash_token(raw_token), Token.expires_at > now_utc())
    )


_bearer = HTTPBearer(auto_error=False)


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: Session = Depends(get_session),
) -> User:
    """Use as a FastAPI dependency. The user always comes from the token, never from the request body."""
    user = user_from_token(session, credentials.credentials) if credentials else None
    if user is None:
        raise AppError("UNAUTHORIZED", "Missing, invalid or expired token")
    return user
