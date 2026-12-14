"""Sentence embeddings with intfloat/multilingual-e5-base (local snapshot, offline)."""
from __future__ import annotations

import os
import time

import numpy as np

from . import textutil

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")


class Embedder:
    def __init__(self, model_path, model_id, revision, device=None):
        import torch
        from sentence_transformers import SentenceTransformer
        if device is None:
            device = "mps" if torch.backends.mps.is_available() else "cpu"
        t0 = time.perf_counter()
        self.model = SentenceTransformer(str(model_path), device=device, trust_remote_code=False)
        self.load_seconds = time.perf_counter() - t0
        self.model_id, self.revision, self.device = model_id, revision, device

    def info(self):
        return {"model_id": self.model_id, "revision": self.revision, "device": self.device,
                "max_seq_length": self.model.max_seq_length, "prefixes": ["query: ", "passage: "]}

    def encode_passages(self, texts, batch_size=16) -> np.ndarray:
        return self.model.encode(["passage: " + t for t in texts], batch_size=batch_size,
                                 normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)

    def encode_queries(self, texts, batch_size=32) -> np.ndarray:
        return self.model.encode(["query: " + t for t in texts], batch_size=batch_size,
                                 normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)


def chunk_text(text: str, max_words: int = 120, overlap_sent: int = 1) -> list[str]:
    """Sentence-based chunks of at most ~max_words words (one-sentence overlap)."""
    sents = textutil.sentences(text)
    if not sents:
        return [text]
    chunks, cur, n = [], [], 0
    for s in sents:
        w = len(s.split())
        if cur and n + w > max_words:
            chunks.append(" ".join(cur))
            cur = cur[-overlap_sent:] if overlap_sent else []
            n = sum(len(x.split()) for x in cur)
        cur.append(s)
        n += w
    if cur:
        chunks.append(" ".join(cur))
    return chunks
