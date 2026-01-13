# api/app/database.py
"""
Database connection and session management using SQLAlchemy with Supabase PostgreSQL.
"""
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from sqlalchemy.pool import NullPool
from typing import AsyncGenerator
import os
from contextlib import asynccontextmanager

from .config import config

# SQLAlchemy Base for ORM models
Base = declarative_base()

# Database engine (async)
engine = None
AsyncSessionLocal = None


def get_database_url() -> str:
    """
    Construct async PostgreSQL connection string for Supabase.
    Format: postgresql+asyncpg://user:password@host:port/database
    """
    # Read from environment or config
    db_host = os.getenv("SUPABASE_DB_HOST", "db.YOUR_PROJECT_ID.supabase.co")
    db_port = os.getenv("SUPABASE_DB_PORT", "54322")  # Local Supabase default
    db_name = os.getenv("SUPABASE_DB_NAME", "postgres")
    db_user = os.getenv("SUPABASE_DB_USER", "postgres")
    db_password = os.getenv("SUPABASE_DB_PASSWORD", "postgres")
    
    return f"postgresql+asyncpg://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"


async def init_db():
    """
    Initialize database engine and session factory.
    Called during application startup.
    """
    global engine, AsyncSessionLocal
    
    database_url = get_database_url()
    
    # Create async engine
    # Using NullPool for serverless/connection pooling via Supabase
    engine = create_async_engine(
        database_url,
        echo=False,  # Set to True for SQL query logging during development
        poolclass=NullPool,  # Supabase handles pooling
        future=True,
    )
    
    # Create session factory
    AsyncSessionLocal = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    
    # Verify connection
    try:
        async with engine.begin() as conn:
            from sqlalchemy import text
            await conn.execute(text("SELECT 1"))
        print("[OK] Database connection established successfully")
    except Exception as e:
        print(f"[FAIL] Database connection failed: {e}")
        raise


async def close_db():
    """
    Close database engine.
    Called during application shutdown.
    """
    global engine
    if engine:
        await engine.dispose()
        print("Database connection closed")


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Dependency to get database session.
    Usage in FastAPI:
        @router.post("/endpoint")
        async def endpoint(db: AsyncSession = Depends(get_db)):
            ...
    """
    if AsyncSessionLocal is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@asynccontextmanager
async def get_db_context():
    """
    Context manager for database session (for use outside FastAPI dependencies).
    Usage:
        async with get_db_context() as db:
            result = await db.execute(...)
    """
    if AsyncSessionLocal is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
