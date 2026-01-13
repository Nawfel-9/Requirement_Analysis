# api/app/auth.py
"""
Supabase authentication and JWT validation.
"""
from fastapi import Header, HTTPException, status
from typing import Optional
import jwt
from jwt import PyJWTError
import httpx
import os
from functools import lru_cache

from .config import config


class SupabaseAuth:
    """Supabase JWT authentication handler."""
    
    def __init__(self):
        self.supabase_url = os.getenv("SUPABASE_URL", "https://YOUR_PROJECT_ID.supabase.co")
        self.supabase_jwt_secret = os.getenv("SUPABASE_JWT_SECRET")
        
        if not self.supabase_jwt_secret:
            raise ValueError(
                "SUPABASE_JWT_SECRET environment variable is required for authentication. "
                "Find it in your Supabase project settings or local .env"
            )
    
    def verify_token(self, token: str) -> dict:
        """
        Verify Supabase JWT token and extract user information.
        
        Args:
            token: JWT token from Authorization header
            
        Returns:
            dict: Decoded token payload with user_id, email, etc.
            
        Raises:
            HTTPException: If token is invalid or expired
        """
        try:
            # Decode and verify JWT
            payload = jwt.decode(
                token,
                self.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
                leeway=60, # Allow 60s clock skew
            )
            
            # Extract user information
            user_id = payload.get("sub")
            if not user_id:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid token: missing user ID"
                )
            
            return {
                "user_id": user_id,
                "email": payload.get("email"),
                "role": payload.get("role", "authenticated"),
                "payload": payload,
            }
        
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has expired"
            )
        except PyJWTError as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid authentication token: {str(e)}"
            )
    
    def extract_token_from_header(self, authorization: Optional[str]) -> str:
        """
        Extract Bearer token from Authorization header.
        
        Args:
            authorization: Authorization header value
            
        Returns:
            str: JWT token
            
        Raises:
            HTTPException: If authorization header is missing or malformed
        """
        if not authorization:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing Authorization header",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        parts = authorization.split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Authorization header format. Expected 'Bearer <token>'",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        return parts[1]


# Singleton instance
@lru_cache()
def get_supabase_auth() -> SupabaseAuth:
    """Get cached SupabaseAuth instance."""
    return SupabaseAuth()


async def get_current_user(
    authorization: Optional[str] = Header(None, alias="Authorization")
) -> dict:
    """
    FastAPI dependency to get current authenticated user.
    
    Usage:
        @router.post("/endpoint")
        async def endpoint(user: dict = Depends(get_current_user)):
            user_id = user["user_id"]
            email = user["email"]
    
    Args:
        authorization: Authorization header with JWT token
        
    Returns:
        dict: User information with user_id, email, role
        
    Raises:
        HTTPException: If authentication fails
    """
    auth = get_supabase_auth()
    token = auth.extract_token_from_header(authorization)
    return auth.verify_token(token)


async def get_optional_user(
    authorization: Optional[str] = Header(None, alias="Authorization")
) -> Optional[dict]:
    """
    FastAPI dependency to get current user (optional).
    Returns None if no authentication provided.
    
    Usage:
        @router.get("/public-endpoint")
        async def endpoint(user: Optional[dict] = Depends(get_optional_user)):
            if user:
                # Authenticated request
               pass
            else:
                # Anonymous request
                pass
    """
    if not authorization:
        return None
    
    try:
        return await get_current_user(authorization)
    except HTTPException:
        return None
