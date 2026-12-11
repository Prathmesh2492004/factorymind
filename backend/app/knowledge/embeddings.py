"""Local text embeddings with fastembed (ONNX, CPU-only, free).

BAAI/bge-small-en-v1.5: 384 dimensions, ~130 MB, downloaded once from the public
Hugging Face hub into FASTEMBED_CACHE_PATH. No API key and no GPU needed.
"""

from __future__ import annotations

import asyncio
import os
import threading

import numpy as np

MODEL_NAME = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384

_model = None
_lock = threading.Lock()


def _get_model():
    global _model
    with _lock:
        if _model is None:
            from fastembed import TextEmbedding

            _model = TextEmbedding(MODEL_NAME, cache_dir=os.getenv("FASTEMBED_CACHE_PATH"))
        return _model


def _embed_passages(texts: list[str]) -> list[np.ndarray]:
    return list(_get_model().passage_embed(texts))


def _embed_query(text: str) -> np.ndarray:
    # query_embed adds the instruction prefix bge models expect for search queries.
    return next(iter(_get_model().query_embed(text)))


async def embed_passages(texts: list[str]) -> list[np.ndarray]:
    return await asyncio.to_thread(_embed_passages, texts)


async def embed_query(text: str) -> np.ndarray:
    return await asyncio.to_thread(_embed_query, text)
