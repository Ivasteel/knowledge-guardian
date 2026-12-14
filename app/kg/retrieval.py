"""Retrieval: SQLite FTS5 BM25 (keyword), e5 embeddings (semantic), hybrid by
reciprocal rank fusion, metadata filters and score-based abstention."""
from __future__ import annotations

import sqlite3
import time

import numpy as np

from . import textutil
from .embeddings import chunk_text


def fts_query(query: str, prefix_len: int | None) -> str:
    terms = []
    for t in textutil.content_tokens(query):
        t = t.replace('"', "")
        if not t:
            continue
        if prefix_len and not t.isdigit() and len(t) > prefix_len and t.isalpha():
            terms.append(f'"{t[:prefix_len]}"*')
        else:
            terms.append(f'"{t}"')
    return " OR ".join(dict.fromkeys(terms))


def doc_matches_filters(meta: dict, filters: dict) -> bool:
    for k, v in (filters or {}).items():
        if v in (None, "", []):
            continue
        have = meta.get(k)
        if isinstance(have, list):
            want = [v] if isinstance(v, str) else list(v)
            hl = [str(x).lower() for x in have]
            if not all(any(str(w).lower() == x or str(w).lower() in x for x in hl) for w in want):
                return False
        else:
            if isinstance(v, list):
                if str(have) not in [str(x) for x in v]:
                    return False
            elif str(have or "").lower() != str(v).lower():
                return False
    return True


class BM25Index:
    """In-memory FTS5 index. docs: list of {id, fields: {col: text}, meta: {...}}."""

    def __init__(self, docs, columns, weights=None, prefix_len=None):
        self.columns = list(columns)
        self.weights = list(weights or [1.0] * len(self.columns))
        self.prefix_len = prefix_len
        self.meta = {d["id"]: d.get("meta", {}) for d in docs}
        self.conn = sqlite3.connect(":memory:")
        cols = ", ".join(self.columns)
        self.conn.execute(f"CREATE VIRTUAL TABLE fts USING fts5(doc_id UNINDEXED, {cols}, "
                          f"tokenize = 'unicode61 remove_diacritics 0')")
        for d in docs:
            vals = [textutil.norm(d["fields"].get(c, "")) for c in self.columns]
            self.conn.execute(f"INSERT INTO fts(doc_id, {cols}) VALUES (?{', ?' * len(self.columns)})",
                              [d["id"]] + vals)
        self.conn.commit()

    def search(self, query, k=10, filters=None):
        q = fts_query(query, self.prefix_len)
        allowed = [i for i, m in self.meta.items() if doc_matches_filters(m, filters or {})]
        if not q or not allowed:
            return []
        w = ", ".join(str(x) for x in self.weights)
        marks = ",".join("?" * len(allowed))
        sql = (f"SELECT doc_id, bm25(fts, 0, {w}) AS s FROM fts WHERE fts MATCH ? AND doc_id IN ({marks}) "
               f"ORDER BY s LIMIT ?")
        try:
            rows = self.conn.execute(sql, [q] + allowed + [k]).fetchall()
        except sqlite3.OperationalError:
            return []
        return [(r[0], -float(r[1])) for r in rows]


class SemanticIndex:
    def __init__(self, embedder, docs, text_key="text", chunk_words=None):
        self.embedder = embedder
        self.meta = {d["id"]: d.get("meta", {}) for d in docs}
        self.ids, texts = [], []
        for d in docs:
            chunks = chunk_text(d[text_key], chunk_words) if chunk_words else [d[text_key]]
            for c in chunks:
                self.ids.append(d["id"])
                texts.append(c)
        t0 = time.perf_counter()
        self.matrix = embedder.encode_passages(texts) if texts else np.zeros((0, 768))
        self.index_seconds = time.perf_counter() - t0

    def search(self, query, k=10, filters=None, qvec=None):
        if qvec is None:
            qvec = self.embedder.encode_queries([query])[0]
        sims = self.matrix @ qvec
        best = {}
        for i, s in zip(self.ids, sims):
            if not doc_matches_filters(self.meta[i], filters or {}):
                continue
            if s > best.get(i, -9):
                best[i] = float(s)
        return sorted(best.items(), key=lambda x: -x[1])[:k]


def rrf(rankings, k=60, top=10):
    scores = {}
    for ranking in rankings:
        for rank, (doc_id, _) in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda x: -x[1])[:top]


class HybridRetriever:
    """B3: BM25 + embeddings fused with reciprocal rank fusion; abstains when the
    semantic top-1 similarity is below a threshold tuned on dev data."""

    def __init__(self, bm25: BM25Index, sem: SemanticIndex, rrf_k=60, depth=30,
                 abstain_sem=None, abstain_bm25=None):
        self.bm25, self.sem, self.rrf_k, self.depth = bm25, sem, rrf_k, depth
        self.abstain_sem, self.abstain_bm25 = abstain_sem, abstain_bm25

    def search(self, query, k=10, filters=None):
        b = self.bm25.search(query, self.depth, filters)
        s = self.sem.search(query, self.depth, filters)
        fused = rrf([b, s], self.rrf_k, top=k)
        sem_top = s[0][1] if s else 0.0
        bm_top = b[0][1] if b else 0.0
        abstain = False
        if self.abstain_sem is not None and sem_top < self.abstain_sem:
            abstain = True
        return {"results": fused, "abstain": abstain, "signals": {"sem_top1": sem_top, "bm25_top1": bm_top}}
