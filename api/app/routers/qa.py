"""Questions about a document: search, scoring by the model, then an answer with citations."""
import json
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .. import llm_client
from ..database import get_db
from ..dependencies import current_conversation
from ..models import ChatMessage, Conversation, Requirement

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/qa", tags=["qa"])

# MATERIALIZED makes PostgreSQL compare every requirement of the conversation. Without it, a
# large conversation uses the approximate index, which looks at about 40 rows and then
# filters them: most of the results asked for are missing.
VECTOR_SEARCH = text("""
    WITH mine AS MATERIALIZED (
        SELECT requirement_id, embedding FROM embeddings WHERE conversation_id = :conv_id
    )
    SELECT r.req_id, r.text, r.rtype_primary, r.priority,
           1 - (mine.embedding <=> CAST(:embedding AS vector)) AS similarity
    FROM mine
    JOIN requirements r ON r.id = mine.requirement_id
    ORDER BY mine.embedding <=> CAST(:embedding AS vector)
    LIMIT :top_k
""")

# Similarity given to the results of the search by words, which does not measure any.
WORD_MATCH, NO_WORD = 0.5, 0.3


class ChatTurn(BaseModel):
    role: str
    content: str


class Question(BaseModel):
    query: str
    top_k: int = 100
    use_llm: bool = True
    use_reranking: bool = True  # the model scores each requirement before the answer
    min_confidence: float = 0.0
    history: list[ChatTurn] | None = None


@router.get("/requirements")
async def list_requirements(
    conversation: Conversation = Depends(current_conversation), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    """All requirements of the document, to choose one when writing a test by hand."""
    found = await db.scalars(
        select(Requirement).where(Requirement.conversation_id == conversation.id).order_by(Requirement.req_id)
    )
    return [{"id": str(r.id), "req_id": r.req_id, "text": r.text, "priority": r.priority} for r in found]


@router.post("", response_class=StreamingResponse)
async def ask(
    body: Question,
    conversation: Conversation = Depends(current_conversation),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Answers with server-sent events: the citations, then the answer piece by piece."""
    results, by_meaning = await search(db, conversation, body)
    if results and by_meaning and body.use_llm and body.use_reranking:
        await rerank(body.query, results)
    results = sorted(results, key=lambda item: item["confidence"], reverse=True)[: body.top_k]
    return StreamingResponse(answer(db, conversation, body, results), media_type="text/event-stream")


async def search(db: AsyncSession, conversation: Conversation, body: Question) -> tuple[list[dict], bool]:
    """The closest requirements, and whether they were found by meaning or only by words."""
    # A requirement without an embedding would silently be missing from the search by meaning.
    in_conversation = Requirement.conversation_id == conversation.id
    by_meaning = not await db.scalar(
        select(Requirement.id).where(in_conversation, ~Requirement.embeddings.any()).limit(1)
    )
    if by_meaning:
        [vector] = await llm_client.embed([body.query])
        rows = await db.execute(VECTOR_SEARCH, {
            "conv_id": str(conversation.id),
            "embedding": json.dumps(vector),
            # Take more than needed, so that the scoring can bring some up.
            "top_k": body.top_k * 2 if body.use_reranking else body.top_k,
        })
        found = [dict(row._mapping) for row in rows]
    else:
        words = [word for word in body.query.lower().split()[:5] if len(word) > 2]
        query = select(Requirement).where(in_conversation).limit(body.top_k)
        if words:
            query = query.where(or_(*(Requirement.text.icontains(word, autoescape=True) for word in words)))
        found = [
            {"req_id": r.req_id, "text": r.text, "rtype_primary": r.rtype_primary, "priority": r.priority,
             "similarity": WORD_MATCH if words else NO_WORD}
            for r in await db.scalars(query)
        ]
    for item in found:
        item["confidence"] = round(similarity_to_confidence(item["similarity"]), 3)
    return [item for item in found if item["confidence"] >= body.min_confidence], by_meaning


async def rerank(question: str, results: list[dict]) -> None:
    """The model scores each requirement. Its score counts for 70% of the confidence."""
    prompt = "\n".join([
        "You are a relevance judge. Score how well each requirement answers the query.",
        "Return ONLY a JSON array of scores from 0.0 to 1.0, one per requirement, in order.",
        "1.0 = perfectly answers the query, 0.0 = completely irrelevant.",
        "",
        f"QUERY: {question}",
        "",
        "REQUIREMENTS:",
        *(f"[{i}] {item['req_id']}: {item['text'][:500]}" for i, item in enumerate(results)),
        "",
        "Return ONLY a JSON array like [0.8, 0.5, 0.9, ...] with no explanation.",
    ])
    try:
        scores = [float(score) for score in llm_client.find_json(await llm_client.generate(prompt), list)]
        if len(scores) != len(results):
            raise ValueError(f"{len(scores)} scores for {len(results)} requirements")
    except Exception as exc:  # keep the confidence of the search
        logger.warning("The scoring of the results failed: %s", exc)
        return
    for item, score in zip(results, scores):
        item["confidence"] = round(0.7 * max(0.0, min(1.0, score)) + 0.3 * item["confidence"], 3)


async def answer(db: AsyncSession, conversation: Conversation, body: Question, results: list[dict]):
    """The events of the answer. The question and the answer are saved at the end."""
    citations = [
        {
            "rank": rank,
            "req_id": item["req_id"],
            "snippet": snippet(item["text"]),
            "similarity": round(item["similarity"], 3),
            "confidence": item["confidence"],
            "confidence_label": confidence_label(item["confidence"]),
            "rtype": item["rtype_primary"],
        }
        for rank, item in enumerate(results, start=1)
    ]
    confidence = results[0]["confidence"] if results else 0.0
    yield event("citations", citations=citations, confidence=confidence)

    if body.use_llm and results:
        content = ""
        try:
            async for token in llm_client.stream(answer_prompt(body.query, results, body.history or [])):
                content += token
                yield event("chunk", token=token)
        except Exception as exc:
            logger.exception("The answer was interrupted")
            yield event("error", error=str(exc))
            return
        db.add(ChatMessage(conversation_id=conversation.id, role="user", content=body.query))
        await db.flush()  # keeps the question before the answer
        db.add(ChatMessage(conversation_id=conversation.id, role="assistant", content=content, citations=citations,
                           meta={"confidence": confidence}))
        await db.commit()
    yield event("done")


def event(kind: str, **values) -> str:
    return f"data: {json.dumps({'type': kind, **values})}\n\n"


def answer_prompt(question: str, results: list[dict], turns: list[ChatTurn]) -> str:
    context = "\n\n".join(
        f"[{r['req_id']}] (Type: {r['rtype_primary']}, Priority: {r['priority']})\n{r['text']}" for r in results
    )
    history = "\n".join(
        f"{'USER' if turn.role.strip().lower() == 'user' else 'ASSISTANT'}: {turn.content.strip()}" for turn in turns[-10:]
    )
    history = f"Previous conversation:\n{history}\n\n" if history else ""
    return (
        "You are an expert assistant answering questions about a requirements document. "
        "Use ONLY the context below; do not invent facts.\n\n"
        f"{history}"
        f"CONTEXT (retrieved requirements):\n{context}\n\n"
        f"QUESTION: {question}\n\n"
        "INSTRUCTIONS:\n"
        "1. First, briefly assess if the context contains information to answer the question.\n"
        "2. If the context fully answers the question, provide a confident answer starting with 'Based on the requirements...'.\n"
        "3. If the context is partially relevant, state 'The available requirements provide partial information...' then give your best answer.\n"
        "4. If the context does not contain relevant information, clearly state 'The retrieved requirements do not contain information about this topic.'\n"
        "5. Always cite requirement IDs (e.g., [REQ-001]) inline when referencing specific requirements.\n\n"
        "Answer:"
    )


def similarity_to_confidence(similarity: float) -> float:
    """
    From a cosine similarity, -1 to 1, to a value between 0 and 1.

    The curve is generous: a text without any relation to the question already gets 0.62.
    """
    return max(0.0, min(1.0, (similarity + 1) / 2)) ** 0.7


def confidence_label(confidence: float) -> str:
    return "high" if confidence >= 0.85 else "medium" if confidence >= 0.65 else "low"


def snippet(content: str, length: int = 200) -> str:
    content = " ".join(content.split())
    return content if len(content) <= length else content[: length - 3] + "..."
