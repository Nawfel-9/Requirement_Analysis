"""Measure what can be measured without a Mistral key, for the report.

    TEST_DATABASE_URL=postgresql+asyncpg://user:password@localhost/empty_db python docs/evaluation/evaluate.py

The database must be EMPTY: the script erases its content. It needs pgvector.

1. Detection of requirements in three small documents with a known answer (sample.py).
2. The confidence shown to the user, as a function of the similarity.
3. Vector search with the query of the API: does the index return the right requirements, and how fast?
"""

import asyncio
import contextlib
import io
import json
import os
import statistics
import sys
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "api"), str(Path(__file__).parent)]
os.environ.setdefault("SUPABASE_JWT_SECRET", "not-used")
os.environ.setdefault("MISTRAL_API_KEY", "not-used")

import numpy as np  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    from app.routers.ingest import Anchor, _detect_requirements_regex  # noqa: E402
    from app.routers.qa import VECTOR_SEARCH, _confidence_label, _cosine_to_confidence  # noqa: E402
    from tests.conftest import MIGRATIONS, SUPABASE_STUB  # noqa: E402
from sample import DOCUMENTS  # noqa: E402

OUT = ROOT / "docs" / "src" / "data" / "results.json"


def detection():
    result = {}
    for name, lines in DOCUMENTS.items():
        chunks = [{"text": line, "anchor": Anchor(kind="line", value=i)} for i, (line, _) in enumerate(lines)]
        with contextlib.redirect_stdout(io.StringIO()):
            found = _detect_requirements_regex(chunks)
        owner = {a.value: r["id"] for r in found for a in r["anchors"]}
        expected = {i for _, i in lines if i}
        result[name] = {
            "expected": len(expected), "found": len(expected & {r["id"] for r in found}),
            "extra": sorted({r["id"] for r in found} - expected),
            "lines_right": sum(owner.get(i) == wanted for i, (_, wanted) in enumerate(lines)), "lines": len(lines),
            "text": [[line, wanted, owner.get(i)] for i, (line, wanted) in enumerate(lines)],
        }
    return result


def confidence():
    similarity = [round(v, 2) for v in np.arange(0, 1.001, 0.05)]
    values = [round(_cosine_to_confidence(s), 3) for s in similarity]
    first = lambda label: next(round(float(s), 3) for s in np.arange(0, 1, 0.001) if _confidence_label(_cosine_to_confidence(s)) == label)
    return {"similarity": similarity, "confidence": values, "medium_from": first("medium"), "high_from": first("high")}


# The query without MATERIALIZED, which lets PostgreSQL use the approximate index
WITH_INDEX = text("""
    SELECT r.id, r.req_id FROM embeddings e JOIN requirements r ON r.id = e.requirement_id
    WHERE e.conversation_id = :conv_id ORDER BY e.embedding <=> CAST(:embedding AS vector) LIMIT :top_k
""")


async def search():
    """How many of the 200 requirements asked for are found, by size of the conversation."""
    rng = np.random.default_rng(0)
    engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
    topics = rng.normal(size=(40, 1024))

    def vectors(n):
        v = topics[rng.integers(0, 40, n)] + rng.normal(size=(n, 1024)) * 1.2
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def literal(v):
        return "[" + ",".join(f"{x:.6f}" for x in v) + "]"

    rows = []
    async with engine.connect() as conn:
        raw = (await conn.get_raw_connection()).driver_connection
        await raw.execute(SUPABASE_STUB)
        for path in sorted(MIGRATIONS.glob("*.sql")):
            await raw.execute(path.read_text(encoding="utf-8"))
        await raw.execute("ALTER TABLE conversations DROP CONSTRAINT conversations_user_id_fkey")

        async def add(count):
            conv = uuid4()
            await raw.execute("INSERT INTO conversations (id, user_id, title) VALUES ($1, $2, 'c')", conv, uuid4())
            ids, stored = [uuid4() for _ in range(count)], vectors(count)
            await raw.copy_records_to_table("requirements", columns=["id", "conversation_id", "req_id", "text", "anchors"],
                                            records=[(i, conv, f"R{n}", "text", "[]") for n, i in enumerate(ids)])
            await raw.executemany(
                "INSERT INTO embeddings (conversation_id, requirement_id, model_name, embedding) "
                "VALUES ($1, $2, 'm', $3::text::vector)", [(conv, i, literal(v)) for i, v in zip(ids, stored)])
            return conv, stored

        async def ask(query, conv, question):
            begin = time.perf_counter()
            result = await conn.execute(query, {"conv_id": conv, "embedding": literal(question), "top_k": 200})
            return {r.req_id for r in result}, (time.perf_counter() - begin) * 1000

        sizes = (200, 500, 1000, 2000, 4000)
        conversations = {size: await add(size) for size in sizes}
        await raw.execute("ANALYZE")
        for size, (conv, stored) in conversations.items():
            row = {"size": size}
            for name, query in (("index", WITH_INDEX), ("project", VECTOR_SEARCH)):
                shares, times = [], []
                for question in vectors(12):
                    # The true answer is computed here, without the database
                    exact = {f"R{n}" for n in np.argsort(-stored @ question)[:200]}
                    found, ms = await ask(query, conv, question)
                    shares.append(len(found & exact) / len(exact))
                    times.append(ms)
                row[name] = {"right": round(100 * statistics.mean(shares)), "ms": round(statistics.median(times), 1)}
            rows.append(row)
            print(row, flush=True)
    await engine.dispose()
    return rows


if __name__ == "__main__":
    data = {"detection": detection(), "confidence": confidence()}
    print(json.dumps(data["detection"]), data["confidence"]["medium_from"], data["confidence"]["high_from"])
    data["search"] = asyncio.run(search())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
