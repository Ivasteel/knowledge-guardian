"""Supplementary labelled condition "cloud model comparison" (synthetic data only).

Runs the same frozen structuring prompt (A) on the eval cases and the same frozen assistant
procedure (E: retrieval with the local e5 index over the cards approved in the local run,
relevance check and answer prompts) on the eval assistant tasks, with the cloud model as the
generator; calls run in a small thread pool. Scored with the same scoring.py. Results are
stored separately in <local run>/cloud_model_comparison/ and never replace the local results."""
from __future__ import annotations

import json
import statistics as stats
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import scoring as S
from cloud_llm import CloudLLM
from common import append_jsonl, write_csv, write_json
from exp_e_assistant import build_kg_retriever
from kg import structuring
from kg.assistant import answer_question

def load_local_a(run_dir: Path):
    outs = {}
    for line in open(run_dir / "A_structuring" / "outputs.jsonl", encoding="utf-8"):
        r = json.loads(line)
        outs[r.pop("case_id")] = r
    return {"outputs": outs}


class _M:
    def __init__(self, llm, emb_models):
        self.llm, self._e = llm, emb_models

    @property
    def embedder(self):
        return self._e.embedder


def run(run, data, local_models, params, local_run_dir: Path, model="claude-sonnet-5-5", workers=4) -> dict:
    out = run.dir / "cloud_model_comparison"
    out.mkdir(parents=True, exist_ok=True)
    cloud = CloudLLM(model=model, log_path=out / "cloud_calls.jsonl")
    res = {"condition": "cloud model comparison (supplementary; synthetic data only)", "model_requested": model}

    # ---- A: structuring with the frozen prompt
    p = params["structuring"]

    def do_case(case):
        md = case.get("metadata", {})
        r = structuring.structure_narrative(cloud, case["narrative"], title=case.get("title", ""),
                                            department=md.get("department", ""), project=md.get("project", ""),
                                            max_tokens=p["max_tokens"], meta={"case_id": case["case_id"]},
                                            prompt_version=params.get("prompt_version", "p1"))
        return case, r

    with ThreadPoolExecutor(max_workers=workers) as ex:
        a_results = list(ex.map(do_case, data["cases"]))
    scores, rows = [], []
    for case, r in a_results:
        sc = S.score_structuring(case, r["output"])
        scores.append(sc)
        append_jsonl(out / "A_outputs.jsonl", {"case_id": case["case_id"], **r})
        rows.append({"case_id": case["case_id"], "seconds": round(r["seconds"], 2), "parse_status": r["parse_status"],
                     "completeness": sc["completeness"]["rate"], "lenient_content_recall": sc["lenient_content"]["recall"],
                     "forbidden": len(sc["forbidden"]["matched"]), "novel_specifics": sc["novel_specifics"]["count"]})
    a_agg = S.aggregate_structuring(scores)
    secs = [r["seconds"] for _, r in a_results]
    a_agg["timing_seconds_per_case"] = {"mean": stats.mean(secs), "median": stats.median(secs), "max": max(secs)}
    a_agg["parse_status_counts"] = {k: sum(1 for _, r in a_results if r["parse_status"] == k)
                                    for k in sorted({r["parse_status"] for _, r in a_results})}
    write_csv(out / "A_per_case.csv", rows)
    res["A_structuring"] = a_agg
    run.log(f"[cloud] A done: lenient={a_agg['lenient_content_micro_recall']} calls={cloud.calls}")

    # ---- E: same retrieval index and cards as the local run, cloud model for relevance and answer
    local_a = load_local_a(local_run_dir)
    retr, retr_assist, cards, _ = build_kg_retriever(data, local_a, _M(cloud, local_models), params)
    ap = params["assistant"]
    narratives = {c["case_id"]: c["narrative"] for c in data["cases"]}
    # retrieval (local embeddings) runs first, sequentially; generation calls run in the pool
    pre = {t["task_id"]: retr_assist.search(t["question"], k=ap["k"]) for t in data["assistant_tasks"]}

    class Fixed:
        def __init__(self, r):
            self.r = r

        def search(self, q, k=3, filters=None):
            return self.r

    def do_task(t):
        return t, answer_question(cloud, Fixed(pre[t["task_id"]]), cards, t["question"], k=ap["k"],
                                  max_tokens=ap["max_tokens"], meta={"task_id": t["task_id"]},
                                  max_chars_per_card=ap["max_chars_per_card"], relevance=ap["relevance_check"])

    with ThreadPoolExecutor(max_workers=workers) as ex:
        e_results = list(ex.map(do_task, data["assistant_tasks"]))
    e_scores, e_rows = [], []
    for t, r in e_results:
        src = "\n".join(narratives[c] for c in r["cited"] if c in narratives)
        sc = S.score_assistant(t, r["answer"], r["cited"], r["abstained"], src)
        e_scores.append(sc)
        append_jsonl(out / "E_answers.jsonl", {"task": t, "result": r, "score": sc})
        e_rows.append({"task_id": t["task_id"], "abstained": r["abstained"], "cited": r["cited"],
                       "key_point_coverage": (sc["key_points"] or {}).get("coverage"), "seconds": round(r["seconds"], 2)})
    e_agg = S.aggregate_assistant(e_scores)
    es = [r["seconds"] for _, r in e_results]
    e_agg["seconds_per_task"] = {"mean": stats.mean(es), "median": stats.median(es), "max": max(es)}
    write_csv(out / "E_per_task.csv", e_rows)
    res["E_assistant"] = e_agg
    res["cloud"] = cloud.info() | {"calls": cloud.calls, "total_cost_usd": round(cloud.cost_usd, 4), "workers": workers}

    local = json.loads((local_run_dir / "metrics_all.json").read_text(encoding="utf-8"))["metrics"]
    la, le = local.get("A_structuring", {}), local.get("E_assistant", {})
    comp = []
    for k in ("completeness_mean", "lenient_content_micro_recall", "forbidden_claim_rate", "novel_specifics_mean_count",
              "missing_information_micro_recall"):
        comp.append({"block": "A", "metric": k, "local_qwen2.5_7b": la.get(k), "cloud": a_agg.get(k)})
    comp.append({"block": "A", "metric": "uncertainty_preservation_rate",
                 "local_qwen2.5_7b": (la.get("uncertainty") or {}).get("preservation_rate"),
                 "cloud": a_agg["uncertainty"]["preservation_rate"]})
    comp.append({"block": "A", "metric": "seconds_per_case_mean (cloud: concurrent calls, wall time per call)",
                 "local_qwen2.5_7b": (la.get("timing_seconds_per_case") or {}).get("mean"),
                 "cloud": a_agg["timing_seconds_per_case"]["mean"]})
    for k in ("key_point_coverage_mean", "required_source_attribution_mean", "citation_precision_mean",
              "forbidden_advice_rate", "answers_without_novel_specifics_share", "abstention_correct_rate"):
        comp.append({"block": "E", "metric": k, "local_qwen2.5_7b": le.get(k), "cloud": e_agg.get(k)})
    res["comparison"] = comp
    write_json(out / "metrics.json", res)
    write_csv(out / "comparison_local_vs_cloud.csv", comp)
    return res
