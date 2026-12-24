"""Who is asking: checks the token that Supabase gives to each user."""
from uuid import UUID

import jwt
from fastapi import Header, HTTPException

from .config import JWT_SECRET


def unauthorized(message: str) -> HTTPException:
    return HTTPException(401, message, headers={"WWW-Authenticate": "Bearer"})


async def get_current_user(authorization: str | None = Header(None)) -> UUID:
    """The ID of the user. Refuses a missing, invalid or expired token."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise unauthorized("Expected the header 'Authorization: Bearer <token>'")
    try:
        # The leeway accepts clocks that differ by up to one minute.
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"], audience="authenticated", leeway=60)
        return UUID(payload["sub"])
    except jwt.ExpiredSignatureError:
        raise unauthorized("The session has expired")
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized("Invalid token")
