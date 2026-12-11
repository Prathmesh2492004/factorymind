"""Password hashing, signed tokens and role checks."""

import pytest
from fastapi import HTTPException

from app.auth import User, hash_password, make_token, read_token, require, verify_password

ALICE = User(7, "alice", "Alice", "supervisor")


def test_password_hash_roundtrip_and_salting():
    h = hash_password("s3cret")
    assert verify_password("s3cret", h)
    assert not verify_password("wrong", h)
    assert hash_password("s3cret") != h          # random salt
    assert not verify_password("x", "garbage")


def test_token_roundtrip():
    user = read_token(make_token(ALICE))
    assert user == ALICE


def test_tampered_or_expired_token_is_rejected():
    token = make_token(ALICE)
    body, sig = token.split(".")
    forged = make_token(User(7, "alice", "Alice", "admin")).split(".")[0] + "." + sig
    assert read_token(forged) is None
    assert read_token(token[:-2] + "xx") is None
    assert read_token("not-a-token") is None
    assert read_token(make_token(ALICE, now=0)) is None   # expired long ago


def test_role_checks():
    check = require("supervisor")
    assert check(ALICE) is ALICE
    assert check(User(1, "root", "Root", "admin")).role == "admin"   # admin always passes
    with pytest.raises(HTTPException) as exc:
        check(User(2, "op", "Op", "operator"))
    assert exc.value.status_code == 403
