"""Experiment E: employee assistant (retrieval over approved cards + local LLM,
citing record ids, abstaining when knowledge is insufficient). No human participants."""
from __future__ import annotations

import statistics as stats

import scoring as S
from common import append_jsonl, write_csv, write_json
from corpus import assistant_card, card_docs
from exp_b_retrieval import build_indexes
from kg.assistant import answer_question
from kg.retrieval import HybridRetriever


def build_kg_retriever(data, a_res, models, params):
    rp, ap = params["retrieval"], params["assistant"]
    outs = {k: v["output"] for k, v in a_res["outputs"].items()}
    docs = card_docs(data["cases"], outs, include_narrative=rp["f3_index_includes_narrative"])
    bm, sem, info = build_indexes(docs, models, rp, columns=("title", "meta", "fields", "body"),
                                  weights=rp["f3_weights"])
    retr = HybridRetriever(bm, sem, rrf_k=rp["rrf_k"], depth=rp["depth"], abstain_sem=rp["abstain_hybrid_sem"])
    # the assistant uses its own (more permissive) retrieval guard; the model may abstain as a second stage
    retr_assist = HybridRetriever(bm, sem, rrf_k=rp["rrf_k"], depth=rp["depth"], abstain_sem=ap["retrieval_abstain_sem"])
    cards = {c["case_id"]: assistant_card(c, outs.get(c["case_id"], {}), ap["context_includes_narrative"],
                                          ap["max_narrative_chars"]) for c in data["cases"]}
    return retr, retr_assist, cards, info


def run(run, data, models, params, a_res) -> dict:
    out = run.sub("E_assistant")
    ap = params["assistant"]
    retr, retr_assist, cards, info = build_kg_retriever(data, a_res, models, params)
    narratives = {c["case_id"]: c["narrative"] for c in data["cases"]}
    scores, rows, answers = [], [], {}
    for i, t in enumerate(data["assistant_tasks"], 1):
        r = answer_question(models.llm, retr_assist, cards, t["question"], k=ap["k"], max_tokens=ap["max_tokens"],
                            meta={"task_id": t["task_id"]}, max_chars_per_card=ap.get("max_chars_per_card", 1800),
                            relevance=ap.get("relevance_check", False))
        src = "\n".join(narratives[c] for c in r["cited"] if c in narratives)
        sc = S.score_assistant(t, r["answer"], r["cited"], r["abstained"], src)
        scores.append(sc)
        answers[t["task_id"]] = r
        append_jsonl(out / "answers.jsonl", {"task": t, "result": r, "score": sc})
        rows.append({"task_id": t["task_id"], "scenario": t["scenario"], "answerable": t["answerable"],
                     "abstained": r["abstained"], "abstained_by": r["abstained_by"], "retrieved": r["retrieved"],
                     "cited": r["cited"], "key_point_coverage": (sc["key_points"] or {}).get("coverage"),
                     "required_source_attribution": sc["required_source_attribution"],
                     "citation_precision": sc["citation_precision"],
                     "forbidden_any": (sc["forbidden"] or {}).get("any"),
                     "novel_specifics": (sc["novel_specifics"] or {}).get("tokens"),
                     "commands_shown_as_text": r["commands"], "seconds": round(r["seconds"], 2),
                     "sem_top1": round(r["signals"]["sem_top1"], 4)})
        run.log(f"E {i}/{len(data['assistant_tasks'])} {t['task_id']}: abst={r['abstained']} cited={r['cited']} "
                f"kp={(sc['key_points'] or {}).get('coverage')} {r['seconds']:.1f}s")
    agg = S.aggregate_assistant(scores)
    secs = [r["seconds"] for r in answers.values()]
    agg["seconds_per_task"] = {"mean": stats.mean(secs), "median": stats.median(secs), "max": max(secs)}
    agg["answers_with_commands_shown_as_text"] = sum(1 for r in answers.values() if r["commands"])
    agg["index"] = info
    write_json(out / "metrics.json", agg)
    write_csv(out / "per_task.csv", rows)
    return {"metrics": agg, "answers": answers, "scores": scores, "retriever": retr, "cards": cards}
