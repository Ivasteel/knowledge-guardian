"""Experiment B: retrieval. B1 keyword (FTS5 BM25 over raw texts), B2 semantic
(e5 embeddings), B3 hybrid (BM25 + embeddings, reciprocal rank fusion).
Metadata queries use their filters in every method. Abstention by a dev-tuned threshold."""
from __future__ import annotations

import time

import numpy as np

import scoring as S
from common import write_csv, write_json
from corpus import raw_docs
from kg.retrieval import BM25Index, SemanticIndex, rrf


def build_indexes(docs, models, rp, text_key="text", columns=("title", "body"), weights=None):
    t0 = time.perf_counter()
    bm = BM25Index(docs, list(columns), weights or rp["b1_weights"], rp["bm25_prefix_len"])
    t_bm = time.perf_counter() - t0
    sem = SemanticIndex(models.embedder, docs, text_key=text_key, chunk_words=rp["semantic_chunk_words"])
    return bm, sem, {"bm25_index_seconds": t_bm, "semantic_index_seconds": sem.index_seconds,
                     "n_docs": len(docs), "n_vectors": len(sem.ids)}


def run_queries(queries, bm, sem, models, rp, methods=("B1", "B2", "B3")):
    """Returns per-method list of dicts with ranked ids, abstention and latency."""
    res = {m: [] for m in methods}
    qvecs = None
    for q in queries:
        filters = q.get("filters") or {}
        t0 = time.perf_counter()
        b = bm.search(q["text"], k=rp["depth"], filters=filters)
        t_b = time.perf_counter() - t0
        t0 = time.perf_counter()
        qv = models.embedder.encode_queries([q["text"]])[0]
        s = sem.search(q["text"], k=rp["depth"], filters=filters, qvec=qv)
        t_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        fused = rrf([b, s], rp["rrf_k"], top=rp["depth"])
        t_f = time.perf_counter() - t0
        b_top = b[0][1] if b else 0.0
        s_top = s[0][1] if s else 0.0
        if "B1" in res:
            res["B1"].append({"query_id": q["query_id"], "ranked": [d for d, _ in b][:10], "scores": [round(x, 4) for _, x in b][:10],
                              "abstained": (not b) or b_top < rp["abstain_bm25"], "top_score": b_top,
                              "latency_ms": t_b * 1000})
        if "B2" in res:
            res["B2"].append({"query_id": q["query_id"], "ranked": [d for d, _ in s][:10], "scores": [round(x, 4) for _, x in s][:10],
                              "abstained": s_top < rp["abstain_sem"], "top_score": s_top, "latency_ms": t_s * 1000})
        if "B3" in res:
            res["B3"].append({"query_id": q["query_id"], "ranked": [d for d, _ in fused][:10],
                              "scores": [round(x, 5) for _, x in fused][:10],
                              "abstained": s_top < rp["abstain_hybrid_sem"], "top_score": s_top,
                              "bm25_top": b_top, "latency_ms": (t_b + t_s + t_f) * 1000})
    return res


def score_method(queries, results, confusers=None):
    qmap = {q["query_id"]: q for q in queries}
    scores = [S.score_retrieval(qmap[r["query_id"]], r["ranked"], r["abstained"]) for r in results]
    agg = S.aggregate_retrieval(scores, queries=[qmap[r["query_id"]] for r in results],
                                ranked_lists=[r["ranked"] for r in results], confuser_pairs=confusers)
    lat = [r["latency_ms"] for r in results]
    agg["latency_ms"] = {"mean": float(np.mean(lat)), "median": float(np.median(lat)),
                         "p95": float(np.percentile(lat, 95)), "max": float(np.max(lat))}
    return scores, agg


def confuser_pairs(data):
    pairs = []
    for c in data["cases"]:
        for o in c.get("confusers", []) or c.get("similar_to", []) or []:
            pairs.append((c["case_id"], o))
    return pairs or None


def run(run, data, models, params) -> dict:
    out = run.sub("B_retrieval")
    rp = params["retrieval"]
    docs = raw_docs(data["cases"])
    bm, sem, idx_info = build_indexes(docs, models, rp)
    res = run_queries(data["queries"], bm, sem, models, rp)
    metrics, rows = {"index": idx_info}, []
    conf = confuser_pairs(data)
    for m, results in res.items():
        scores, agg = score_method(data["queries"], results, conf)
        metrics[m] = agg
        write_json(out / f"{m}_results.json", results)
        write_json(out / f"{m}_scores.json", scores)
        for r, s in zip(results, scores):
            rows.append({"method": m, "query_id": r["query_id"], "type": s["type"], "answerable": s["answerable"],
                         "abstained": r["abstained"], "abstention_correct": s["abstention_correct"],
                         "top_score": round(r["top_score"], 4), "ranked_top5": r["ranked"][:5],
                         **({k: v for k, v in s["ranking"].items()} if s["ranking"] else {}),
                         "latency_ms": round(r["latency_ms"], 2)})
        run.log(f"B {m}: top1={agg['overall']['ranking']['top1']:.3f} top3={agg['overall']['ranking']['top3']:.3f} "
                f"mrr={agg['overall']['ranking']['mrr10']:.3f} abstF1={agg['abstention']['f1']:.3f}")
    write_json(out / "metrics.json", metrics)
    write_csv(out / "per_query.csv", rows)
    return {"metrics": metrics, "results": res}
