# api/tests/test_auth.py
"""
Tests for authentication and authorization.
"""
import pytest
from fastapi import HTTPException
from uuid import uuid4

from app.auth import SupabaseAuth, get_current_user
import jwt


class TestSupabaseAuth:
    """Tests for SupabaseAuth class."""
    
    def test_init_requires_jwt_secret(self, monkeypatch):
        """Test that SupabaseAuth requires SUPABASE_JWT_SECRET."""
        monkeypatch.delenv("SUPABASE_JWT_SECRET", raising=False)
        
        with pytest.raises(ValueError, match="SUPABASE_JWT_SECRET"):
            SupabaseAuth()
    
    def test_extract_token_from_header_success(self):
        """Test successful token extraction from Bearer header."""
        auth = SupabaseAuth()
        token = auth.extract_token_from_header("Bearer test-token-123")
        assert token == "test-token-123"
    
    def test_extract_token_from_header_missing(self):
        """Test error when Authorization header is missing."""
        auth = SupabaseAuth()
        
        with pytest.raises(HTTPException) as exc_info:
            auth.extract_token_from_header(None)
        
        assert exc_info.value.status_code == 401
        assert "Missing Authorization header" in exc_info.value.detail
    
    def test_extract_token_from_header_malformed(self):
        """Test error when Authorization header is malformed."""
        auth = SupabaseAuth()
        
        with pytest.raises(HTTPException) as exc_info:
            auth.extract_token_from_header("InvalidFormat")
        
        assert exc_info.value.status_code == 401
        assert "Invalid Authorization header format" in exc_info.value.detail
    
    def test_verify_token_success(self, monkeypatch):
        """Test successful JWT token verification."""
        secret = "test-secret-key-with-at-least-32-chars"
        monkeypatch.setenv("SUPABASE_JWT_SECRET", secret)
        
        auth = SupabaseAuth()
        
        # Create a valid JWT
        user_id = str(uuid4())
        payload = {
            "sub": user_id,
            "email": "test@example.com",
            "role": "authenticated",
            "aud": "authenticated"
        }
        token = jwt.encode(payload, secret, algorithm="HS256")
        
        # Verify token
        result = auth.verify_token(token)
        
        assert result["user_id"] == user_id
        assert result["email"] == "test@example.com"
        assert result["role"] == "authenticated"
    
    def test_verify_token_missing_user_id(self, monkeypatch):
        """Test error when token is missing user ID (sub claim)."""
        secret = "test-secret-key-with-at-least-32-chars"
        monkeypatch.setenv("SUPABASE_JWT_SECRET", secret)
        
        auth = SupabaseAuth()
        
        # Create JWT without sub claim
        payload = {
            "email": "test@example.com",
            "aud": "authenticated"
        }
        token = jwt.encode(payload, secret, algorithm="HS256")
        
        with pytest.raises(HTTPException) as exc_info:
            auth.verify_token(token)
        
        assert exc_info.value.status_code == 401
        assert "missing user ID" in exc_info.value.detail
    
    def test_verify_token_invalid_signature(self, monkeypatch):
        """Test error when token has invalid signature."""
        secret = "test-secret-key-with-at-least-32-chars"
        monkeypatch.setenv("SUPABASE_JWT_SECRET", secret)
        
        auth = SupabaseAuth()
        
        # Create token with different secret
        wrong_secret = "wrong-secret-key-with-at-least-32-chars!!"
        payload = {"sub": str(uuid4()), "aud": "authenticated"}
        token = jwt.encode(payload, wrong_secret, algorithm="HS256")
        
        with pytest.raises(HTTPException) as exc_info:
            auth.verify_token(token)
        
        assert exc_info.value.status_code == 401
        assert "Invalid authentication token" in exc_info.value.detail


@pytest.mark.asyncio
class TestGetCurrentUser:
    """Tests for get_current_user dependency."""
    
    async def test_get_current_user_success(self, monkeypatch):
        """Test successful user extraction from valid token."""
        secret = "test-secret-key-with-at-least-32-chars"
        monkeypatch.setenv("SUPABASE_JWT_SECRET", secret)
        
        user_id = str(uuid4())
        payload = {
            "sub": user_id,
            "email": "test@example.com",
            "aud": "authenticated"
        }
        token = jwt.encode(payload, secret, algorithm="HS256")
        
        user = await get_current_user(authorization=f"Bearer {token}")
        
        assert user["user_id"] == user_id
        assert user["email"] == "test@example.com"
    
    async def test_get_current_user_no_header(self):
        """Test error when Authorization header is missing."""
        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(authorization=None)
        
        assert exc_info.value.status_code == 401
