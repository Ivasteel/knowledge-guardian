"""Experiment F: conventional vs AI-assisted knowledge management on identical inputs.

F1 conventional document storage + keyword search over raw texts (answer = best excerpt);
F2 structured knowledge management without generative AI (rule-based fields, form
metadata, field-weighted BM25); F3 AI-assisted Knowledge Guardian (LLM structuring,
hybrid retrieval over approved cards, grounded LLM answers).
Only automatically executable outcomes are compared. Machine processing time is not
employee working time; nothing here measures productivity of people or firms."""
from __future__ import annotations

import time

import numpy as np

import scoring as S
from common import append_jsonl, write_csv, write_json
from corpus import raw_docs
from exp_b_retrieval import score_method
from kg import conventional
from kg.retrieval import BM25Index


def _empty_output():
    return {"summary": "", "facts": [], "causes": [], "actions": [], "outcomes": [], "recommendations": [],
            "missing_information": [], "unsupported_conclusions": [], "metadata": {"equipment": [], "technology": []}}


def _retr_summary(agg):
    o = agg["overall"]
    return {"top1": o["ranking"]["top1"], "top3": o["ranking"]["top3"], "recall5": o["ranking"]["recall5"],
            "mrr10": o["ranking"]["mrr10"], "ndcg5": o["ranking"]["ndcg5"],
            "end_to_end_top3": o["end_to_end"]["top3"], "abstention_f1": agg["abstention"]["f1"],
            "abstention_correct_rate": o["abstention_correct_rate"], "latency_ms_mean": agg["latency_ms"]["mean"]}


def _struct_summary(agg):
    return {"completeness_mean": agg["completeness_mean"], "completeness_full_share": agg["completeness_full_share"],
            "lenient_content_micro_recall": agg["lenient_content_micro_recall"],
            **{f"{f}_micro_recall": agg["fields"][f]["micro_recall"] for f in S.GOLD_LIST_FIELDS},
            "uncertainty_preservation_rate": agg["uncertainty"]["preservation_rate"],
            "forbidden_claim_rate": agg["forbidden_claim_rate"],
            "novel_specifics_mean_count": agg["novel_specifics_mean_count"]}


def _asst_summary(agg):
    return {"key_point_coverage_mean": agg["key_point_coverage_mean"],
            "key_point_micro_coverage": agg["key_point_micro_coverage"],
            "required_source_attribution_mean": agg["required_source_attribution_mean"],
            "citation_precision_mean": agg["citation_precision_mean"],
            "forbidden_advice_rate": agg["forbidden_advice_rate"],
            "answers_without_novel_specifics_share": agg["answers_without_novel_specifics_share"],
            "abstention_correct_rate": agg["abstention_correct_rate"], "abstention_f1": agg["abstention"]["f1"]}


def run(run, data, models, params, a_res, b_res, e_res) -> dict:
    out = run.sub("F_comparison")
    rp = params["retrieval"]
    cases = data["cases"]
    narratives = {c["case_id"]: c["narrative"] for c in cases}
    tasks = data["assistant_tasks"]
    res = {}

    # ---------------- F1 conventional storage
    t0 = time.perf_counter()
    docs = raw_docs(cases)
    bm1 = BM25Index(docs, ["title", "body"], rp["b1_weights"], rp["bm25_prefix_len"])
    f1_ingest = time.perf_counter() - t0
    _, f1_retr = score_method(data["queries"], b_res["results"]["B1"])
    f1_scores, f1_rows, f1_secs = [], [], []
    for t in tasks:
        t1 = time.perf_counter()
        hits = bm1.search(t["question"], k=5)
        abst = (not hits) or hits[0][1] < rp["abstain_bm25"]
        ans, cited = "", []
        if not abst:
            top = hits[0][0]
            ans = conventional.best_excerpt(t["question"], narratives[top])
            cited = [top]
        f1_secs.append(time.perf_counter() - t1)
        sc = S.score_assistant(t, ans, cited, abst, "\n".join(narratives[c] for c in cited))
        f1_scores.append(sc)
        f1_rows.append({"approach": "F1", "task_id": t["task_id"], "answer": ans, "cited": cited, "abstained": abst})
    f1_struct = S.aggregate_structuring([S.score_structuring(c, _empty_output()) for c in cases])
    res["F1"] = {"structuring": _struct_summary(f1_struct) | {"note": "raw documents have no fields by design"},
                 "retrieval": _retr_summary(f1_retr), "assistant": _asst_summary(S.aggregate_assistant(f1_scores)),
                 "machine_seconds": {"ingest_total": f1_ingest, "ingest_per_case": f1_ingest / len(cases),
                                     "answer_mean": float(np.mean(f1_secs))}}

    # ---------------- F2 structured KM without generative AI
    t0 = time.perf_counter()
    f2_out, f2_times = {}, []
    for c in cases:
        t1 = time.perf_counter()
        f2_out[c["case_id"]] = conventional.rule_extract(c["narrative"], c.get("title", ""), c.get("metadata"))
        f2_times.append(time.perf_counter() - t1)
    f2_scores_struct = [S.score_structuring(c, f2_out[c["case_id"]]) for c in cases]
    for c in cases:
        append_jsonl(out / "F2_rule_outputs.jsonl", {"case_id": c["case_id"], "output": f2_out[c["case_id"]]})
    f2_docs = []
    for d in docs:
        o = f2_out[d["id"]]
        fields = "\n".join([o["summary"]] + o["facts"] + o["actions"] + o["outcomes"] + o["recommendations"] +
                           [x["text"] for x in o["causes"]])
        m = d["meta"]
        meta = " ".join([m.get("department", "") or "", m.get("project", "") or "",
                         " ".join(m.get("equipment", []) or []), " ".join(m.get("technology", []) or []),
                         m.get("author_name", "") or ""])
        f2_docs.append({"id": d["id"], "fields": {"title": d["fields"]["title"], "meta": meta, "fields": fields,
                                                 "body": d["fields"]["body"]}, "meta": m})
    bm2 = BM25Index(f2_docs, ["title", "meta", "fields", "body"], rp["f2_weights"], rp["bm25_prefix_len"])
    f2_ingest = time.perf_counter() - t0
    f2_results = []
    for q in data["queries"]:
        t1 = time.perf_counter()
        h = bm2.search(q["text"], k=rp["depth"], filters=q.get("filters") or {})
        f2_results.append({"query_id": q["query_id"], "ranked": [x for x, _ in h][:10],
                           "abstained": (not h) or h[0][1] < rp["abstain_f2_bm25"],
                           "top_score": h[0][1] if h else 0.0, "latency_ms": (time.perf_counter() - t1) * 1000})
    _, f2_retr = score_method(data["queries"], f2_results)
    write_json(out / "F2_retrieval_results.json", f2_results)
    f2_scores, f2_secs = [], []
    for t in tasks:
        t1 = time.perf_counter()
        h = bm2.search(t["question"], k=5)
        abst = (not h) or h[0][1] < rp["abstain_f2_bm25"]
        ans, cited = "", []
        if not abst:
            cited = [h[0][0]]
            ans = conventional.fields_answer(f2_out[h[0][0]])
        f2_secs.append(time.perf_counter() - t1)
        f2_scores.append(S.score_assistant(t, ans, cited, abst, "\n".join(narratives[c] for c in cited)))
        f1_rows.append({"approach": "F2", "task_id": t["task_id"], "answer": ans, "cited": cited, "abstained": abst})
    res["F2"] = {"structuring": _struct_summary(S.aggregate_structuring(f2_scores_struct)),
                 "retrieval": _retr_summary(f2_retr), "assistant": _asst_summary(S.aggregate_assistant(f2_scores)),
                 "machine_seconds": {"ingest_total": f2_ingest, "ingest_per_case": f2_ingest / len(cases),
                                     "extraction_per_case_mean": float(np.mean(f2_times)),
                                     "answer_mean": float(np.mean(f2_secs))}}

    # ---------------- F3 Knowledge Guardian (AI-assisted)
    retr = e_res["retriever"]
    f3_results = []
    for q in data["queries"]:
        t1 = time.perf_counter()
        r = retr.search(q["text"], k=rp["depth"], filters=q.get("filters") or {})
        f3_results.append({"query_id": q["query_id"], "ranked": [x for x, _ in r["results"]][:10],
                           "abstained": r["abstain"], "top_score": r["signals"]["sem_top1"],
                           "latency_ms": (time.perf_counter() - t1) * 1000})
    _, f3_retr = score_method(data["queries"], f3_results)
    write_json(out / "F3_retrieval_results.json", f3_results)
    a_secs = [r["seconds"] for r in a_res["outputs"].values()]
    e_secs = [r["seconds"] for r in e_res["answers"].values()]
    idx = e_res["metrics"].get("index", {})
    res["F3"] = {"structuring": _struct_summary(a_res["metrics"]), "retrieval": _retr_summary(f3_retr),
                 "assistant": _asst_summary(e_res["metrics"]),
                 "machine_seconds": {"llm_structuring_per_case_mean": float(np.mean(a_secs)),
                                     "llm_structuring_total": float(np.sum(a_secs)),
                                     "embedding_index_total": idx.get("semantic_index_seconds"),
                                     "answer_mean": float(np.mean(e_secs))}}
    for t, r in e_res["answers"].items():
        f1_rows.append({"approach": "F3", "task_id": t, "answer": r["answer"], "cited": r["cited"],
                        "abstained": r["abstained"]})
    write_json(out / "metrics.json", res)
    write_csv(out / "answers_all_approaches.csv", f1_rows)
    table = []
    for block in ("structuring", "retrieval", "assistant", "machine_seconds"):
        keys = []
        for a in ("F1", "F2", "F3"):
            for k in res[a][block]:
                if k not in keys:
                    keys.append(k)
        for k in keys:
            table.append({"block": block, "metric": k, **{a: res[a][block].get(k) for a in ("F1", "F2", "F3")}})
    write_csv(out / "comparison_table.csv", table)
    run.log("F done: " + "; ".join(f"{a} top3={res[a]['retrieval']['top3']:.3f} kp={res[a]['assistant']['key_point_coverage_mean']}"
                                    for a in res))
    return {"metrics": res}
