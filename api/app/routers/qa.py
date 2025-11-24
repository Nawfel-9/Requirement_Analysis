# api/app/routers/qa.py
from fastapi import APIRouter, Header
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
from ..config import config
from ..session import get_session_dir,get_conversation_dir
from pathlib import Path
import faiss, json, numpy as np, httpx

router = APIRouter(prefix="/qa", tags=["qa"])

class ChatTurn(BaseModel):
    role: str
    content: str


class QAQuery(BaseModel):
    query: str
    top_k: int = 3
    use_llm: bool = True
    min_confidence: float = 0.0  # NEW: filter out ultra-weak matches
    history: Optional[List[ChatTurn]] = None

def _snippet(text: str, max_len: int = 200) -> str:
    t = " ".join(text.split())
    return t if len(t) <= max_len else t[:max_len - 3] + "..."

def _confidence_from_distance(d: float) -> float:
    # Simple monotonic mapping: lower distance → higher confidence
    return float(1.0 / (1.0 + d))

@router.post("")
async def qa(req: QAQuery, x_session_id: str | None = Header(default=None),x_conversation_id: str | None = Header(default=None)):
    
    base = get_conversation_dir(x_session_id, x_conversation_id)
    reqs_path = base / "reqs.jsonl"
    index_path = base / "indexes/req_index.faiss"

    if not index_path.exists():
        return {"error": "No FAISS index found. Run /index first."}

    # Load all REQs
    reqs = [json.loads(line) for line in reqs_path.open(encoding="utf-8")]

    async with httpx.AsyncClient() as client:
        # 1) Embed the query
        r = await client.post(
            "http://ollama:11434/api/embeddings",
            json={"model": config.embed_model, "prompt": req.query},
            timeout=60,
        )
        emb_json = r.json()
        if "embedding" not in emb_json:
            return {"error": "Embedding model did not return 'embedding' key", "raw": emb_json}

        q_emb = np.array(emb_json["embedding"], dtype="float32")

        # 2) FAISS search
        index = faiss.read_index(str(index_path))
        D, I = index.search(np.expand_dims(q_emb, axis=0), req.top_k)

        # Pairs of (row_index, distance)
        pairs = [(int(idx), float(dist)) for idx, dist in zip(I[0], D[0])]

        # De-duplicate by requirement ID (fallback to row index)
        uniq_pairs = []
        seen = set()
        for i, d in pairs:
            if i < 0 or i >= len(reqs):
                continue
            req_id = reqs[i].get("id") or f"row-{i}"
            if req_id in seen:
                continue
            seen.add(req_id)
            uniq_pairs.append((i, d))

        # Use uniq_pairs downstream
        ranked = []
        for i, d in uniq_pairs:
            conf = round(_confidence_from_distance(d), 3)
            if conf < req.min_confidence:
                continue
            ritem = reqs[i]
            ranked.append({
                "match": ritem,
                "distance": d,
                "confidence": conf,
                "anchor": (ritem.get("anchors") or [None])[0],
            })

        # Sort by confidence desc
        ranked.sort(key=lambda x: x["confidence"], reverse=True)

        # 4) Make citations array (sorted), and matches with confidence
        citations = []
        matches = []
        for rank, ritem in enumerate(ranked, start=1):
            m = ritem["match"]
            citations.append({
                "rank": rank,
                "id": m.get("id"),
                "snippet": _snippet(m.get("text", "")),
                "anchor": ritem["anchor"],
                "distance": ritem["distance"],
                "confidence": ritem["confidence"],
            })
            # include confidence in each match for UI
            m_with_conf = dict(m)
            m_with_conf["confidence"] = ritem["confidence"]
            matches.append(m_with_conf)

        if not req.use_llm:
            return {"query": req.query, "citations": citations, "matches": matches}

        # 5) LLM answer using the sorted, filtered context
        context = "\n".join([m.get("text", "") for m in matches])
        if not context.strip():
            return {"query": req.query, "answer": "", "citations": [], "matches": []}

        history_block = ""
        if req.history:
            formatted = []
            for turn in req.history[-10:]:
                role = (turn.role or "user").strip().lower()
                label = "USER" if role == "user" else "ASSISTANT"
                formatted.append(f"{label}: {turn.content.strip()}")
            if formatted:
                history_block = "Previous conversation:\n" + "\n".join(formatted) + "\n\n"

        prompt = (
            "You are answering questions about a requirements document. "
            "Use ONLY the context below verbatim; do not invent facts.\n\n"
            f"{history_block}"
            f"CONTEXT:\n{context}\n\n"
            f"QUESTION: {req.query}\n\n"
            "Answer concisely and cite requirement IDs inline when relevant."
        )

        r = await client.post(
            "http://ollama:11434/api/generate",
            json={"model": config.model, "prompt": prompt, "stream": False},
            timeout=120,
        )
        gen_json = r.json()
        answer = gen_json.get("response", "")

        return {"query": req.query, "answer": answer, "citations": citations, "matches": matches}
