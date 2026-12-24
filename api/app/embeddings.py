"""Prepares requirements for the search by meaning."""
from sqlalchemy.ext.asyncio import AsyncSession

from . import llm_client
from .config import EMBED_MODEL
from .models import Embedding, Requirement


async def add_embeddings(db: AsyncSession, requirements: list[Requirement]) -> None:
    """All or nothing: a requirement without an embedding would never be found by the search."""
    vectors = await llm_client.embed([requirement.text for requirement in requirements])
    db.add_all(
        Embedding(conversation_id=item.conversation_id, requirement_id=item.id, model_name=EMBED_MODEL, embedding=vector)
        for item, vector in zip(requirements, vectors, strict=True)
    )
