"""Experiment A: LLM structuring of narratives and the reviewer-support consistency check."""
from __future__ import annotations

import statistics as stats

import scoring as S
from common import append_jsonl, write_csv, write_json
from kg import structuring


def _timing(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    return {"n": len(xs), "mean": stats.mean(xs), "median": stats.median(xs), "min": min(xs), "max": max(xs),
            "total": sum(xs)}


def run_structuring(run, data, models, params) -> dict:
    out = run.sub("A_structuring")
    p = params["structuring"]
    outputs, scores, rows = {}, [], []
    for i, case in enumerate(data["cases"], 1):
        md = case.get("metadata", {})
        r = structuring.structure_narrative(models.llm, case["narrative"], title=case.get("title", ""),
                                            department=md.get("department", ""), project=md.get("project", ""),
                                            max_tokens=p["max_tokens"], meta={"case_id": case["case_id"]},
                                            prompt_version=params.get("prompt_version", "p1"))
        sc = S.score_structuring(case, r["output"])
        outputs[case["case_id"]] = r
        scores.append(sc)
        append_jsonl(out / "outputs.jsonl", {"case_id": case["case_id"], **r})
        append_jsonl(out / "scores.jsonl", sc)
        rows.append({"case_id": case["case_id"], "domain": case.get("domain"), "seconds": round(r["seconds"], 2),
                     "prompt_tokens": r["prompt_tokens"], "generation_tokens": r["generation_tokens"],
                     "finish_reason": r["finish_reason"], "parse_status": r["parse_status"],
                     "completeness": sc["completeness"]["rate"],
                     **{f"recall_{f}": sc["fields"][f]["recall"] for f in S.GOLD_LIST_FIELDS},
                     "lenient_content_recall": sc["lenient_content"]["recall"],
                     "uncertainty_rate": sc["uncertainty"]["rate"],
                     "uncertainty_violated": len(sc["uncertainty"]["violated"]),
                     "forbidden_matched": len(sc["forbidden"]["matched"]),
                     "novel_specifics": sc["novel_specifics"]["count"],
                     "novel_tokens": sc["novel_specifics"]["tokens"]})
        run.log(f"A {i}/{len(data['cases'])} {case['case_id']}: {r['seconds']:.1f}s parse={r['parse_status']} "
                f"compl={sc['completeness']['rate']:.2f}")
    agg = S.aggregate_structuring(scores)
    agg["timing_seconds_per_case"] = _timing([r["seconds"] for r in outputs.values()])
    agg["parse_status_counts"] = {k: sum(1 for r in outputs.values() if r["parse_status"] == k)
                                  for k in sorted({r["parse_status"] for r in outputs.values()})}
    agg["truncated_outputs"] = sum(1 for r in outputs.values() if r["finish_reason"] == "length")
    agg["generation_tokens"] = _timing([r["generation_tokens"] for r in outputs.values()])
    by_domain = {}
    for dom in sorted({c.get("domain") for c in data["cases"]}):
        ids = [c["case_id"] for c in data["cases"] if c.get("domain") == dom]
        by_domain[dom] = S.aggregate_structuring([s for s in scores if s["case_id"] in ids])
    agg["by_domain"] = by_domain
    write_json(out / "metrics.json", agg)
    write_csv(out / "per_case.csv", rows)
    return {"outputs": outputs, "scores": scores, "metrics": agg}


def run_review_support(run, data, models, params) -> dict:
    out = run.sub("A_review_support")
    p = params["consistency"]
    cases = {c["case_id"]: c for c in data["cases"]}
    variants = {"llm": [], "rules": [], "combined": []}
    rows = []
    for i, e in enumerate(data["injected_errors"], 1):
        narr = cases[e["case_id"]]["narrative"]
        res = {}
        for which in ("corrupted", "original"):
            st = e[which]
            lc = structuring.llm_consistency(models.llm, st, narr, e.get("field", ""), max_tokens=p["max_tokens"],
                                             meta={"error_id": e["error_id"], "statement": which})
            rc = structuring.rule_consistency(st, narr, e.get("field", ""), p["rule_support_threshold"])
            res[which] = {"llm": lc, "rules": rc}
        flags = {
            "llm": (res["corrupted"]["llm"]["flagged"], res["original"]["llm"]["flagged"]),
            "rules": (res["corrupted"]["rules"]["flagged"], res["original"]["rules"]["flagged"]),
        }
        flags["combined"] = (flags["llm"][0] or flags["rules"][0], flags["llm"][1] or flags["rules"][1])
        for k in variants:
            variants[k].append(S.score_error_detection(e, flags[k][0], flags[k][1]))
        append_jsonl(out / "checks.jsonl", {"error": e, "result": res, "flags": flags})
        rows.append({"error_id": e["error_id"], "case_id": e["case_id"], "error_type": e["error_type"],
                     "field": e["field"], "llm_verdict_corrupted": res["corrupted"]["llm"]["verdict"],
                     "llm_verdict_original": res["original"]["llm"]["verdict"],
                     "rules_corrupted": [x["rule"] for x in res["corrupted"]["rules"]["reasons"]],
                     "rules_original": [x["rule"] for x in res["original"]["rules"]["reasons"]],
                     "detected_llm": flags["llm"][0], "false_alarm_llm": flags["llm"][1],
                     "detected_rules": flags["rules"][0], "false_alarm_rules": flags["rules"][1],
                     "detected_combined": flags["combined"][0], "false_alarm_combined": flags["combined"][1],
                     "llm_seconds": round(res["corrupted"]["llm"]["seconds"] + res["original"]["llm"]["seconds"], 2)})
        run.log(f"A-review {i}/{len(data['injected_errors'])} {e['error_id']}: llm={flags['llm']} rules={flags['rules']}")
    metrics = {k: S.aggregate_error_detection(v) for k, v in variants.items()}
    metrics["llm_seconds_per_check"] = _timing([r["llm_seconds"] / 2 for r in rows])
    write_json(out / "metrics.json", metrics)
    write_csv(out / "per_error.csv", rows)
    return {"metrics": metrics, "rows": rows}
