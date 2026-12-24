"""Requests to Mistral. To use another provider, replace these three functions."""
import json
import re
from functools import cache
from itertools import cycle
from typing import Any, AsyncIterator

from mistralai import Mistral

from .config import EMBED_MODEL, MISTRAL_API_KEYS, MISTRAL_MODEL

# Limits of one embedding request, well below those of Mistral.
MAX_TEXT_LENGTH = 8_000
MAX_BATCH_LENGTH = 30_000


@cache
def _clients() -> cycle:
    return cycle([Mistral(api_key=key) for key in MISTRAL_API_KEYS])


def _request(prompt: str) -> dict[str, Any]:
    return {"model": MISTRAL_MODEL, "messages": [{"role": "user", "content": prompt}], "temperature": 0.7}


async def generate(prompt: str) -> str:
    response = await next(_clients()).chat.complete_async(**_request(prompt))
    return response.choices[0].message.content


async def stream(prompt: str) -> AsyncIterator[str]:
    """The same answer, piece by piece."""
    async for event in await next(_clients()).chat.stream_async(**_request(prompt)):
        if token := event.data.choices[0].delta.content:
            yield token


async def embed(texts: list[str]) -> list[list[float]]:
    """The meaning of each text, as 1,024 numbers."""
    vectors: list[list[float]] = []
    batch: list[str] = []
    for text in [*(text[:MAX_TEXT_LENGTH] for text in texts), None]:
        if batch and (text is None or sum(map(len, batch)) + len(text) > MAX_BATCH_LENGTH):
            response = await next(_clients()).embeddings.create_async(model=EMBED_MODEL, inputs=batch)
            vectors += [item.embedding for item in response.data]
            batch = []
        if text is not None:
            batch.append(text)
    return vectors


def find_json(answer: str, kind: type) -> Any:
    """The list or dictionary in an answer that may contain other text. ValueError if there is none."""
    match = re.search(r"\[.*\]" if kind is list else r"\{.*\}", answer, re.DOTALL)
    if not match:
        raise ValueError(f"No JSON {kind.__name__} in the answer of the model")
    return json.loads(match.group(0))
