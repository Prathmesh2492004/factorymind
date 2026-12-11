"""Logins and roles, with no extra dependencies: scrypt password hashes and HMAC-signed tokens.

Roles:
  operator    runs the floor: injects demo faults, starts investigations, uses chat
  supervisor  operator rights + approves, revises or rejects work orders
  technician  marks approved work done (and uses chat)
  admin       everything, plus knowledge-base re-indexing
Reading dashboards is public: this is a demo, and the WebSocket stream carries no secrets.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from dataclasses import dataclass

import asyncpg
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import settings

log = logging.getLogger("auth")

ROLES = ("operator", "supervisor", "technician", "admin")
TOKEN_TTL_S = 12 * 3600

# Demo accounts, created on first start. The password comes from DEMO_PASSWORD.
DEMO_USERS = [
    ("operator", "Neha Rao", "operator", None),
    ("supervisor", "Arjun Mehta", "supervisor", None),
    ("technician", "Ravi Kulkarni", "technician", 1),
    ("admin", "Plant Admin", "admin", None),
]

_secret = settings.auth_secret.encode() if settings.auth_secret else secrets.token_bytes(32)
if not settings.auth_secret:
    log.warning("AUTH_SECRET not set: using a random one, so logins end when the backend restarts")


@dataclass(frozen=True)
class User:
    id: int
    username: str
    name: str
    role: str
    technician_id: int | None = None

    def public(self) -> dict:
        return {"id": self.id, "username": self.username, "name": self.name, "role": self.role}


# ---------- passwords ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
    return hmac.compare_digest(digest.hex(), digest_hex)


# ---------- tokens ----------
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_token(user: User, now: float | None = None) -> str:
    payload = {"sub": user.id, "u": user.username, "n": user.name, "r": user.role,
               "t": user.technician_id, "exp": int((time.time() if now is None else now) + TOKEN_TTL_S)}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_secret, body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(token: str, now: float | None = None) -> User | None:
    try:
        body, sig = token.split(".")
    except ValueError:
        return None
    expected = _b64(hmac.new(_secret, body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        p = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if p.get("exp", 0) < (time.time() if now is None else now) or p.get("r") not in ROLES:
        return None
    return User(p["sub"], p["u"], p["n"], p["r"], p.get("t"))


# ---------- database ----------
async def ensure_demo_users(pool: asyncpg.Pool) -> None:
    if await pool.fetchval("SELECT count(*) FROM users"):
        return
    for username, name, role, tech in DEMO_USERS:
        await pool.execute(
            "INSERT INTO users (username, name, role, password_hash, technician_id) VALUES ($1, $2, $3, $4, $5) "
            "ON CONFLICT (username) DO NOTHING",
            username, name, role, hash_password(settings.demo_password), tech)
    log.info("created %d demo users", len(DEMO_USERS))


async def authenticate(pool: asyncpg.Pool, username: str, password: str) -> User | None:
    row = await pool.fetchrow("SELECT * FROM users WHERE username = $1", username.strip().lower())
    if row is None:
        hash_password(password)  # same cost either way, so timing doesn't reveal valid usernames
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    return User(row["id"], row["username"], row["name"], row["role"], row["technician_id"])


# ---------- FastAPI dependencies ----------
_bearer = HTTPBearer(auto_error=False)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> User:
    user = read_token(creds.credentials) if creds else None
    if user is None:
        raise HTTPException(401, "Sign in to do this", headers={"WWW-Authenticate": "Bearer"})
    return user


def require(*roles: str):
    """Dependency: the signed-in user must have one of these roles (admin always passes)."""
    def check(user: User = Depends(current_user)) -> User:
        if user.role != "admin" and user.role not in roles:
            raise HTTPException(403, f"Needs the {' or '.join(roles)} role; you are signed in as {user.role}")
        return user
    return check
