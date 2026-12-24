"""Import of a document. The answer is immediate, and the work continues in the background."""
import asyncio
import hashlib
import logging
import tempfile
import time
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Header, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import database
from ..auth import get_current_user
from ..detection import find_requirements
from ..embeddings import add_embeddings
from ..extraction import READERS, read_document
from ..models import Conversation, Document, IngestionRun, Requirement

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ingest", tags=["ingest"])


class IngestResult(BaseModel):
    message: str = "Ingestion started in background"
    conversation_id: str
    status: str = "processing"


@router.post("", status_code=202)
async def ingest(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: UUID = Depends(get_current_user),
    db: AsyncSession = Depends(database.get_db),
    x_conversation_id: str | None = Header(None),
) -> IngestResult:
    """Adds a document to a conversation, or to a new one when the header names none of the user's."""
    name = Path(file.filename or "")
    if name.suffix.lower() not in READERS:
        raise HTTPException(400, f"Unsupported file type '{name.suffix}'. Use one of {', '.join(READERS)}.")

    conversation = None
    try:
        conversation = await db.scalar(
            select(Conversation).where(Conversation.id == UUID(x_conversation_id or ""), Conversation.user_id == user)
        )
    except ValueError:
        pass  # no header, or an ID made by the page for a new conversation
    if not conversation:
        conversation = Conversation(user_id=user, title=name.stem or "Conversation")
        db.add(conversation)
    conversation.ready = False
    await db.commit()

    background_tasks.add_task(import_document, conversation.id, name.name, await file.read())
    return IngestResult(conversation_id=str(conversation.id))


async def import_document(conversation_id: UUID, name: str, content: bytes) -> None:
    """Reads the document and saves its requirements. The result is recorded in ingestion_runs."""
    started = time.monotonic()
    run = IngestionRun(conversation_id=conversation_id, status="success", meta={"file_name": name})
    try:
        async with database.session_scope() as db:
            await save_requirements(db, run, name, content)
    except Exception as exc:
        logger.exception("The import of a document failed")
        run = IngestionRun(conversation_id=conversation_id, status="failed", error_message=str(exc)[:500],
                           meta={"file_name": name})
    run.elapsed_sec = round(time.monotonic() - started, 3)
    async with database.session_scope() as db:
        db.add(run)
        # Also after a failure, otherwise the page would wait forever.
        await db.execute(update(Conversation).where(Conversation.id == conversation_id).values(ready=True))


async def save_requirements(db: AsyncSession, run: IngestionRun, name: str, content: bytes) -> None:
    suffix = Path(name).suffix.lower()
    # Reading a large file takes seconds: a thread leaves the API free for the other users.
    lines = await asyncio.to_thread(read_content, content, suffix)
    digest = hashlib.sha256(content).hexdigest()
    same = select(Document.id).where(Document.conversation_id == run.conversation_id, Document.file_hash == digest)
    if await db.scalar(same):
        raise ValueError("This document is already in the conversation")
    document = Document(
        conversation_id=run.conversation_id,
        file_name=name,
        file_size_bytes=len(content),
        file_hash=digest,
        parser_type=suffix[1:],
        chunk_count=len(lines),
    )
    db.add(document)
    await db.flush()

    taken = set(await db.scalars(select(Requirement.req_id).where(Requirement.conversation_id == run.conversation_id)))
    requirements = [
        Requirement(
            conversation_id=run.conversation_id,
            document_id=document.id,
            req_id=item["id"],
            title=item["id"],
            text=item["text"],
            rtype_primary=item["types"][0],
            rtypes=item["types"],
            priority=item["priority"],
            anchors=item["anchors"],
        )
        for item in await find_requirements(lines, taken)
    ]
    db.add_all(requirements)
    await db.flush()
    run.document_id = document.id
    run.requirements_extracted = len(requirements)
    try:
        await add_embeddings(db, requirements)
    except Exception as exc:  # the requirements stay useful: the search then uses words
        logger.exception("The preparation of the search failed")
        run.status, run.error_message = "partial", str(exc)[:500]


def read_content(content: bytes, suffix: str) -> list[dict]:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"document{suffix}"
        path.write_bytes(content)
        return read_document(path)
