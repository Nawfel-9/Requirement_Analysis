"""Who can use the API."""
import time
from uuid import uuid4

import jwt
import pytest
from fastapi import HTTPException

from app.auth import get_current_user
from app.config import JWT_SECRET


def header(secret=JWT_SECRET, **payload):
    return "Bearer " + jwt.encode({"aud": "authenticated", **payload}, secret, algorithm="HS256")


async def test_valid_token_gives_the_user():
    user = uuid4()
    assert await get_current_user(header(sub=str(user))) == user


@pytest.mark.parametrize("authorization", [
    None,
    "Basic abc",
    "Bearer",
    "Bearer not-a-token",
    header(email="no-user-id@example.com"),
    header(sub=str(uuid4()), secret="another-secret-key-with-at-least-32-chars"),
    header(sub=str(uuid4()), aud="someone-else"),
    header(sub=str(uuid4()), exp=time.time() - 3600),
])
async def test_other_requests_are_refused(authorization):
    with pytest.raises(HTTPException) as error:
        await get_current_user(authorization)
    assert error.value.status_code == 401
