"""Parameter tuning on DEV data only (never reads datasets/eval/).

    python experiments/tune_dev.py --dev-run results/dev_runs/<run_id>

Uses the structured outputs of a dev run (A) for the Knowledge Guardian index. Writes
results/dev_runs/tuning_<UTC>.json with every candidate and the selected values; the
selected values are then copied into config/frozen_params.json and frozen."""
from __future__ import annotations

import argparse
import itertools
import json
import math
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import scoring as S  # noqa: E402
from common import KG_ROOT, Models, load_split, utc_stamp, write_json  # noqa: E402
from corpus import card_docs, raw_docs  # noqa: E402
from kg import conventional, media  # noqa: E402
from kg.retrieval import BM25Index, SemanticIndex, rrf  # noqa: E402


def pick_threshold(pos_scores, neg_scores):
    """pos = scores of answerable items (should be >= t), neg = unanswerable (should be < t).
    Separable -> midpoint of the gap; else the midpoint of the interval with best balanced accuracy."""
    if not pos_scores or not neg_scores:
        return None, None
    cands = sorted(set(pos_scores + neg_scores))
    mids = [cands[0] - 1e-6] + [(a + b) / 2 for a, b in zip(cands, cands[1:])] + [cands[-1] + 1e-6]
    best, best_t = -1, None
    for t in mids:
        tpr = sum(1 for s in neg_scores if s < t) / len(neg_scores)
        tnr = sum(1 for s in pos_scores if s >= t) / len(pos_scores)
        bal = (tpr + tnr) / 2
        if bal > best + 1e-12:
            best, best_t = bal, t
    return best_t, best


def mrr(queries, ranked):
    sc = [S.score_retrieval(q, r, False) for q, r in zip(queries, ranked)]
    agg = S.aggregate_retrieval(sc)
    return agg["overall"]["ranking"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev-run", required=True)
    args = ap.parse_args()
    dev_run = Path(args.dev_run)
    data = load_split("dev")
    models = Models()
    qs = data["queries"]
    ans_q = [q for q in qs if q["answerable"]]
    out = {"split": "dev", "dev_run": str(dev_run), "candidates": []}
    docs = raw_docs(data["cases"])
    sem_cache = {}
    for prefix, w, chunk in itertools.product([None, 4, 5, 6], [[1.0, 1.0], [2.0, 1.0]], [None, 80]):
        bm = BM25Index(docs, ["title", "body"], w, prefix)
        if chunk not in sem_cache:
            sem_cache[chunk] = SemanticIndex(models.embedder, docs, chunk_words=chunk)
        sem = sem_cache[chunk]
        rb, rs, rh = [], [], []
        for q in ans_q:
            b = bm.search(q["text"], 30, q.get("filters") or {})
            s = sem.search(q["text"], 30, q.get("filters") or {})
            rb.append([d for d, _ in b])
            rs.append([d for d, _ in s])
            rh.append([d for d, _ in rrf([b, s], 60, 30)])
        out["candidates"].append({"bm25_prefix_len": prefix, "b1_weights": w, "semantic_chunk_words": chunk,
                                  "B1": mrr(ans_q, rb), "B2": mrr(ans_q, rs), "B3": mrr(ans_q, rh)})
    # selection rule fixed in advance: highest B3 MRR, ties -> highest B1 MRR, then the a-priori defaults (5, [2,1], None)
    default = (5, [2.0, 1.0], None)

    def key(c):
        return (round(c["B3"]["mrr10"], 6), round(c["B1"]["mrr10"], 6),
                (c["bm25_prefix_len"], c["b1_weights"], c["semantic_chunk_words"]) == default)
    best = max(out["candidates"], key=key)
    sel = {"bm25_prefix_len": best["bm25_prefix_len"], "b1_weights": best["b1_weights"],
           "semantic_chunk_words": best["semantic_chunk_words"]}
    # thresholds with the selected configuration (queries + assistant questions)
    bm = BM25Index(docs, ["title", "body"], sel["b1_weights"], sel["bm25_prefix_len"])
    sem = SemanticIndex(models.embedder, docs, chunk_words=sel["semantic_chunk_words"])
    items = [(q["text"], q["answerable"], q.get("filters") or {}) for q in qs] + \
            [(t["question"], t["answerable"], {}) for t in data["assistant_tasks"]]
    b_pos, b_neg, s_pos, s_neg = [], [], [], []
    for text, ans, flt in items:
        b = bm.search(text, 5, flt)
        s = sem.search(text, 5, flt)
        (b_pos if ans else b_neg).append(b[0][1] if b else 0.0)
        (s_pos if ans else s_neg).append(s[0][1] if s else 0.0)
    sel["abstain_bm25"], bal_b = pick_threshold(b_pos, b_neg)
    sel["abstain_sem"], bal_s = pick_threshold(s_pos, s_neg)
    sel["abstain_hybrid_sem"] = sel["abstain_sem"]
    out["threshold_scores"] = {"bm25_answerable": b_pos, "bm25_unanswerable": b_neg,
                               "sem_answerable": s_pos, "sem_unanswerable": s_neg,
                               "balanced_acc_bm25": bal_b, "balanced_acc_sem": bal_s}
    # F2 (rule fields) BM25 threshold
    f2 = {c["case_id"]: conventional.rule_extract(c["narrative"], c.get("title", ""), c.get("metadata")) for c in data["cases"]}
    f2_docs = [{"id": d["id"], "fields": {"title": d["fields"]["title"], "meta": " ".join(
        [d["meta"].get("department", ""), d["meta"].get("project", ""), " ".join(d["meta"].get("equipment", [])),
         " ".join(d["meta"].get("technology", [])), d["meta"].get("author_name", "")]),
        "fields": "\n".join([f2[d["id"]]["summary"]] + f2[d["id"]]["facts"] + f2[d["id"]]["actions"] + f2[d["id"]]["outcomes"]
                            + f2[d["id"]]["recommendations"] + [x["text"] for x in f2[d["id"]]["causes"]]),
        "body": d["fields"]["body"]}, "meta": d["meta"]} for d in docs]
    bm2 = BM25Index(f2_docs, ["title", "meta", "fields", "body"], [3.0, 2.0, 1.5, 1.0], sel["bm25_prefix_len"])
    p2, n2 = [], []
    for text, ans, flt in items:
        h = bm2.search(text, 5, flt)
        (p2 if ans else n2).append(h[0][1] if h else 0.0)
    sel["abstain_f2_bm25"], bal2 = pick_threshold(p2, n2)
    out["threshold_scores"]["f2_answerable"], out["threshold_scores"]["f2_unanswerable"] = p2, n2
    # Knowledge Guardian index over structured cards from the dev run: semantic threshold check
    outs = {}
    p = dev_run / "A_structuring" / "outputs.jsonl"
    if p.exists():
        for line in open(p, encoding="utf-8"):
            r = json.loads(line)
            outs[r["case_id"]] = r["output"]
        cdocs = card_docs(data["cases"], outs, include_narrative=True)
        csem = SemanticIndex(models.embedder, cdocs, chunk_words=sel["semantic_chunk_words"])
        cp, cn = [], []
        for text, ans, flt in items:
            s = csem.search(text, 5, flt)
            (cp if ans else cn).append(s[0][1] if s else 0.0)
        t_card, bal_c = pick_threshold(cp, cn)
        out["threshold_scores"]["card_sem_answerable"], out["threshold_scores"]["card_sem_unanswerable"] = cp, cn
        out["threshold_scores"]["card_threshold"], out["threshold_scores"]["balanced_acc_card"] = t_card, bal_c
        sel["abstain_hybrid_sem"] = t_card
        # assistant: two-stage abstention. The retrieval guard keeps every dev answerable item (largest threshold
        # with zero false abstentions on dev); the remaining abstention is left to the model instruction.
        sel["assistant_abstain_sem"] = round(min(cp) - 0.005, 4)
    # scene-change threshold from the dev video fixture
    vids = list((dev_run / "C_media").glob("*/fixture/video_clean.mp4"))
    if vids:
        v = vids[0]
        man = json.loads((v.parent / "fixture_manifest.json").read_text(encoding="utf-8"))
        r = subprocess.run([media.FFMPEG, "-hide_banner", "-i", str(v), "-vf", "select='gte(scene,0)',metadata=print:file=-",
                            "-an", "-f", "null", "-"], capture_output=True, text=True)
        lines = r.stdout.splitlines()
        scores = []
        for i, l in enumerate(lines):
            if "scene_score" in l and i > 0 and "pts_time:" in lines[i - 1]:
                t = float(lines[i - 1].split("pts_time:")[1].split()[0])
                scores.append((t, float(l.split("=")[1])))
        changes = man["slide_change_times"][1:]
        at_change = [max([s for t, s in scores if abs(t - c) <= 0.1] or [0.0]) for c in changes]
        other = [s for t, s in scores if not any(abs(t - c) <= 0.1 for c in changes)]
        thr = math.sqrt(max(other) * min(at_change)) if at_change and other and max(other) > 0 else None
        out["scene"] = {"video": str(v), "min_score_at_changes": min(at_change) if at_change else None,
                        "max_score_elsewhere": max(other) if other else None, "selected_threshold": thr}
        sel["scene_threshold"] = round(thr, 4) if thr else None
    out["selected"] = sel
    path = KG_ROOT / "results" / "dev_runs" / f"tuning_{utc_stamp()}.json"
    write_json(path, out)
    print(json.dumps(sel, indent=1))
    print("written", path)


if __name__ == "__main__":
    main()
