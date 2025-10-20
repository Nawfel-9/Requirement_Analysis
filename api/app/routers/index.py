from fastapi import APIRouter
from pydantic import BaseModel
from pathlib import Path
from typing import List, Dict, Any
from ..config import config
import faiss, json, numpy as np, httpx, hashlib

router = APIRouter(prefix="/index", tags=["index"])

class IndexRequest(BaseModel):
    mode: str = "rebuild"          # "rebuild" | "append"
    dedupe_by: str = "id"          # "id" | "text_hash"

INDEX_NAME = "req_index.faiss"
META_NAME  = "req_index.meta.json"

def _text_hash(s: str) -> str:
    return hashlib.md5(s.encode("utf-8")).hexdigest()

def _load_reqs(reqs_path: Path) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in reqs_path.open(encoding="utf-8")]

def _load_meta(meta_path: Path) -> Dict[str, Any]:
    if not meta_path.exists():
        return {"seen_keys": [], "count": 0, "dim": None}
    return json.loads(meta_path.read_text(encoding="utf-8"))

def _save_meta(meta_path: Path, meta: Dict[str, Any]):
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

async def _embed_many(texts: List[str], model: str) -> np.ndarray:
    embs = []
    async with httpx.AsyncClient() as client:
        for t in texts:
            r = await client.post(
                "http://ollama:11434/api/embeddings",
                json={"model": model, "prompt": t[:1000]},
                timeout=60,
            )
            ej = r.json()
            if "embedding" not in ej:
                raise RuntimeError(f"Embedding error: {ej}")
            embs.append(np.array(ej["embedding"], dtype="float32"))
    return np.vstack(embs) if embs else np.zeros((0, 0), dtype="float32")

@router.post("")
async def build_index(body: IndexRequest):
    storage   = Path(config.storage_dir)
    reqs_path = storage / "reqs.jsonl"
    index_dir = storage / "indexes"
    index_dir.mkdir(parents=True, exist_ok=True)
    index_path = index_dir / INDEX_NAME
    meta_path  = index_dir / META_NAME

    if not reqs_path.exists():
        return {"error": "No reqs.jsonl found. Run /ingest first."}

    reqs = _load_reqs(reqs_path)

    # 1) Decide keys for dedupe
    def key_of(item: Dict[str, Any]) -> str:
        if body.dedupe_by == "text_hash":
            return _text_hash(item.get("text", ""))
        # default: by REQ id
        return item.get("id") or _text_hash(item.get("text", ""))

    # 2) Load meta and decide what to (re)index
    meta = _load_meta(meta_path)

    if body.mode == "rebuild" or not index_path.exists():
        to_index = reqs
        seen_keys = []
        index = None  # will recreate
    else:
        # append mode
        seen = set(meta.get("seen_keys", []))
        to_index = [r for r in reqs if key_of(r) not in seen]
        seen_keys = meta.get("seen_keys", [])
        index = faiss.read_index(str(index_path))

    # 3) If nothing to do
    if not to_index and body.mode == "append" and index_path.exists():
        return {
            "mode": body.mode,
            "added": 0,
            "skipped": len(reqs),
            "count_total": meta.get("count", 0),
            "index_path": str(index_path),
            "message": "No new items to append (all seen)."
        }

    # 4) Embed texts
    texts = [r.get("text", "") for r in to_index]
    if not texts:
        # rebuild but empty file?
        if body.mode == "rebuild":
            # write empty index/meta cleanly
            empty = faiss.IndexFlatL2(1)  # placeholder dim; won't be used
            faiss.write_index(empty, str(index_path))
            _save_meta(meta_path, {"seen_keys": [], "count": 0, "dim": None})
            return {"mode": body.mode, "added": 0, "skipped": 0, "count_total": 0, "index_path": str(index_path)}
        # append with no new texts
        return {
            "mode": body.mode, "added": 0, "skipped": len(reqs),
            "count_total": meta.get("count", 0), "index_path": str(index_path)
        }

    mat = await _embed_many(texts, config.embed_model)
    dim = mat.shape[1] if mat.size else None

    # 5) Create or append index
    if body.mode == "rebuild" or not index_path.exists():
        index = faiss.IndexFlatL2(dim)
        index.add(mat)
        faiss.write_index(index, str(index_path))
        # update meta from scratch
        new_seen = [key_of(r) for r in to_index]
        meta = {"seen_keys": new_seen, "count": len(new_seen), "dim": dim}
        _save_meta(meta_path, meta)
        return {
            "mode": body.mode, "added": len(to_index), "skipped": 0,
            "count_total": len(to_index), "dim": dim, "index_path": str(index_path)
        }
    else:
        # append mode
        # sanity: dim must match
        if meta.get("dim") is not None and meta["dim"] != dim:
            return {"error": f"Dimension mismatch: existing={meta['dim']} new={dim}"}
        index.add(mat)
        faiss.write_index(index, str(index_path))
        # extend meta
        add_keys = [key_of(r) for r in to_index]
        meta["seen_keys"] = seen_keys + add_keys
        meta["count"] = len(meta["seen_keys"])
        meta["dim"] = dim
        _save_meta(meta_path, meta)
        return {
            "mode": body.mode, "added": len(to_index),
            "skipped": len(reqs) - len(to_index),
            "count_total": meta["count"], "dim": dim,
            "index_path": str(index_path)
        }