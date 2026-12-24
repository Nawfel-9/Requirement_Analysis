"""Connection to the PostgreSQL database of Supabase."""
from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base
from sqlalchemy.pool import NullPool

from .config import DATABASE_URL

Base = declarative_base()

# Supabase shares its connections between clients, so none is kept open here.
engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
new_session = async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """A session that saves its changes at the end, or cancels them after an error."""
    async with new_session() as session, session.begin():
        yield session


async def get_db() -> AsyncIterator[AsyncSession]:
    """The session of a request. Each address saves its own changes with commit()."""
    async with new_session() as session:
        yield session
