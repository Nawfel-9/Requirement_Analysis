# api/app/routers/index.py
from fastapi import APIRouter, Header
from pydantic import BaseModel
from pathlib import Path
from typing import List, Dict, Any
from ..config import config
from ..session import get_conversation_dir
import faiss, json, numpy as np, httpx, hashlib, time, os

# MLflow is optional: if not installed, logging is skipped gracefully
try:
    import mlflow  # type: ignore
    _MLFLOW_OK = True
except Exception:
    _MLFLOW_OK = False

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
    """Embed a list of texts via Ollama. Sequential calls (Ollama embeddings are not batched)."""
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
async def build_index(body: IndexRequest,x_session_id: str | None = Header(default=None),x_conversation_id: str | None = Header(default=None)):
    t0 = time.time()
    base = get_conversation_dir(x_session_id, x_conversation_id)
    reqs_path = base / "reqs.jsonl"
    index_dir = base / "indexes"
    index_dir.mkdir(parents=True, exist_ok=True)
    index_path = index_dir / INDEX_NAME
    meta_path  = index_dir / META_NAME

    if not reqs_path.exists():
        return {"error": "No reqs.jsonl found. Run /ingest first."}

    reqs = _load_reqs(reqs_path)

    # 1) Deduping key per item
    def key_of(item: Dict[str, Any]) -> str:
        if body.dedupe_by == "text_hash":
            return _text_hash(item.get("text", ""))
        return item.get("id") or _text_hash(item.get("text", ""))

    # 2) Load meta; decide what to index
    meta = _load_meta(meta_path)

    if body.mode == "rebuild" or not index_path.exists():
        # Dedupe on rebuild to avoid indexing duplicates from reqs.jsonl
        seen = set()
        to_index = []
        for r in reqs:
            k = key_of(r)
            if k in seen:
                continue
            seen.add(k)
            to_index.append(r)
        seen_keys = []  # starting fresh
        index = None    # will recreate
    else:
        # append mode
        seen = set(meta.get("seen_keys", []))
        to_index = [r for r in reqs if key_of(r) not in seen]
        seen_keys = meta.get("seen_keys", [])
        index = faiss.read_index(str(index_path))

    # 3) Nothing to do?
    if not to_index and body.mode == "append" and index_path.exists():
        out = {
            "mode": body.mode,
            "added": 0,
            "skipped": len(reqs),
            "count_total": meta.get("count", 0),
            "index_path": str(index_path),
            "message": "No new items to append (all seen)."
        }
        # MLflow (optional)
        if _MLFLOW_OK:
            try:
                mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
                mlflow.set_experiment("indexing")
                with mlflow.start_run(run_name=f"{body.mode}-{body.dedupe_by}"):
                    mlflow.log_params({
                        "mode": body.mode,
                        "dedupe_by": body.dedupe_by,
                        "embed_model": config.embed_model,
                    })
                    mlflow.log_metrics({
                        "added": 0,
                        "skipped": len(reqs),
                        "count_total": meta.get("count", 0),
                        "duration_sec": round(time.time() - t0, 3),
                    })
                    # artifacts (index/meta may already exist)
                    if index_path.exists():
                        mlflow.log_artifact(str(index_path))
                    if meta_path.exists():
                        mlflow.log_artifact(str(meta_path))
            except Exception:
                pass
        return out

    # 4) Embed texts
    texts = [r.get("text", "") for r in to_index]
    if not texts:
        # rebuild but empty file?
        if body.mode == "rebuild":
            empty = faiss.IndexFlatL2(1)  # placeholder dim; won't be used
            faiss.write_index(empty, str(index_path))
            _save_meta(meta_path, {"seen_keys": [], "count": 0, "dim": None})
            out = {"mode": body.mode, "added": 0, "skipped": 0, "count_total": 0, "index_path": str(index_path)}
            if _MLFLOW_OK:
                try:
                    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
                    mlflow.set_experiment("indexing")
                    with mlflow.start_run(run_name=f"{body.mode}-{body.dedupe_by}"):
                        mlflow.log_params({
                            "mode": body.mode,
                            "dedupe_by": body.dedupe_by,
                            "embed_model": config.embed_model,
                        })
                        mlflow.log_metrics({"added": 0, "skipped": 0, "count_total": 0, "duration_sec": round(time.time() - t0, 3)})
                        mlflow.log_artifact(str(index_path))
                        mlflow.log_artifact(str(meta_path))
                except Exception:
                    pass
            return out
        # append with no new texts
        out = {
            "mode": body.mode, "added": 0, "skipped": len(reqs),
            "count_total": meta.get("count", 0), "index_path": str(index_path)
        }
        if _MLFLOW_OK:
            try:
                mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
                mlflow.set_experiment("indexing")
                with mlflow.start_run(run_name=f"{body.mode}-{body.dedupe_by}"):
                    mlflow.log_params({
                        "mode": body.mode,
                        "dedupe_by": body.dedupe_by,
                        "embed_model": config.embed_model,
                    })
                    mlflow.log_metrics({
                        "added": 0,
                        "skipped": len(reqs),
                        "count_total": meta.get("count", 0),
                        "duration_sec": round(time.time() - t0, 3),
                    })
                    if index_path.exists():
                        mlflow.log_artifact(str(index_path))
                    if meta_path.exists():
                        mlflow.log_artifact(str(meta_path))
            except Exception:
                pass
        return out

    mat = await _embed_many(texts, config.embed_model)
    dim = mat.shape[1] if mat.size else None

    # 5) Create or append index
    if body.mode == "rebuild" or not index_path.exists():
        index = faiss.IndexFlatL2(dim)
        index.add(mat)
        faiss.write_index(index, str(index_path))
        # meta from scratch
        new_seen = [key_of(r) for r in to_index]
        meta = {"seen_keys": new_seen, "count": len(new_seen), "dim": dim}
        _save_meta(meta_path, meta)
        out = {
            "mode": body.mode, "added": len(to_index), "skipped": 0,
            "count_total": len(to_index), "dim": dim, "index_path": str(index_path)
        }
    else:
        # append mode (check dimension)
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
        out = {
            "mode": body.mode, "added": len(to_index),
            "skipped": len(reqs) - len(to_index),
            "count_total": meta["count"], "dim": dim,
            "index_path": str(index_path)
        }

    # 6) MLflow logging (optional)
    if _MLFLOW_OK:
        try:
            mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
            mlflow.set_experiment("indexing")
            with mlflow.start_run(run_name=f"{body.mode}-{body.dedupe_by}"):
                mlflow.log_params({
                    "mode": body.mode,
                    "dedupe_by": body.dedupe_by,
                    "embed_model": config.embed_model,
                })
                mlflow.log_metrics({
                    "added": out.get("added", 0),
                    "skipped": out.get("skipped", 0),
                    "count_total": out.get("count_total", 0),
                    "dim": dim or 0,
                    "duration_sec": round(time.time() - t0, 3),
                })
                mlflow.log_artifact(str(index_path))
                mlflow.log_artifact(str(meta_path))
        except Exception:
            # Never fail the endpoint because of MLflow
            pass

    return out
