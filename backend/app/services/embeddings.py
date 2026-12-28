"""Embeddings: OpenAI-compatible API when configured, deterministic hashing otherwise.

The hashing embedder keeps the system fully runnable offline (tests, CI, demos without a key).
It is lexical, not semantic, so retrieval quality is lower; the eval report states which ran."""

import hashlib
import math
import re

from app.config import get_settings
from app.models import EMBEDDING_DIM

_TOKEN = re.compile(r"[a-zäöüß0-9]+")


def _hash_embed(text: str) -> list[float]:
    vec = [0.0] * EMBEDDING_DIM
    tokens = _TOKEN.findall(text.lower())
    grams = tokens + [a + "_" + b for a, b in zip(tokens, tokens[1:], strict=False)]
    for tok in grams:
        # stem-ish: also hash the 5-char prefix so "mieter"/"mieterin" overlap
        for t in {tok, tok[:5]}:
            h = int.from_bytes(hashlib.blake2b(t.encode(), digest_size=8).digest(), "big")
            vec[h % EMBEDDING_DIM] += 1.0 if (h >> 63) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed_texts(texts: list[str]) -> tuple[list[list[float]], str]:
    """Return (vectors, provider_name)."""
    settings = get_settings()
    if not texts:
        return [], "none"
    if settings.use_remote_embeddings:
        from langchain_openai import OpenAIEmbeddings

        emb = OpenAIEmbeddings(
            model=settings.embedding_model,
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            dimensions=EMBEDDING_DIM if "text-embedding-3" in settings.embedding_model else None,
            check_embedding_ctx_length=False,
        )
        try:
            return emb.embed_documents(texts), f"openai:{settings.embedding_model}"
        except Exception:  # noqa: BLE001 - degrade gracefully, never fail an upload on embeddings
            if settings.embedding_provider == "openai":
                raise
    return [_hash_embed(t) for t in texts], "hash"


def embed_query(text: str) -> list[float]:
    return embed_texts([text])[0][0]
