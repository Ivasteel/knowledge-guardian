"""POST-HOC diagnostic (designed after the eval run, reported separately from the primary results).

The fixed scoring rule counts every token with a digit or Latin letter as a "specific". The
assistant is instructed to number its steps and to cite record ids in brackets, so step numbers
("1.") and ids ("[IT-04]") are counted as novel specifics, and a step number can complete a
forbidden-advice keyword pair (e.g. "utc" + "3"). This diagnostic re-applies the SAME scoring
function (scoring.score_assistant) to the answers after removing only the step numbers at line
starts and the bracketed record ids. scoring.py and the primary metrics are not changed.

Called through run_all.py (the only module that reads datasets/eval/):
    python experiments/run_all.py --posthoc-markup results/<run_id>
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import scoring as S
from common import write_json

STEP = re.compile(r"(?m)^\s*\d+[.)]\s*")
CITE = re.compile(r"\[[A-Za-z]+-\d+(?:\s*[,;]\s*[A-Za-z]+-\d+)*\]")


def strip_markup(text: str) -> str:
    return CITE.sub("", STEP.sub("", text or ""))


def diagnose(answers_path: Path, data) -> dict:
    narr = {c["case_id"]: c["narrative"] for c in data["cases"]}
    tasks = {t["task_id"]: t for t in data["assistant_tasks"]}
    raw, clean, rows = [], [], []
    for line in open(answers_path, encoding="utf-8"):
        a = json.loads(line)
        t = tasks[a["task"]["task_id"]]
        r = a["result"]
        src = "\n".join(narr[c] for c in r["cited"] if c in narr)
        s_raw = S.score_assistant(t, r["answer"], r["cited"], r["abstained"], src)
        s_clean = S.score_assistant(t, strip_markup(r["answer"]), r["cited"], r["abstained"], src)
        raw.append(s_raw)
        clean.append(s_clean)
        if not r["abstained"]:
            rows.append({"task_id": t["task_id"], "novel_raw": s_raw["novel_specifics"]["tokens"],
                         "novel_without_markup": s_clean["novel_specifics"]["tokens"],
                         "forbidden_raw": s_raw["forbidden"]["matched"],
                         "forbidden_without_markup": s_clean["forbidden"]["matched"]})
    ar, ac = S.aggregate_assistant(raw), S.aggregate_assistant(clean)
    keys = ("key_point_coverage_mean", "forbidden_advice_rate", "answers_without_novel_specifics_share",
            "novel_specifics_rate_mean")
    return {"note": "post-hoc diagnostic; primary metrics unchanged", "as_scored": {k: ar[k] for k in keys},
            "without_step_numbers_and_citation_ids": {k: ac[k] for k in keys}, "per_answer": rows}


def run(run_dir: Path, data) -> dict:
    out = {}
    for sub, name in (("E_assistant", "answers.jsonl"), ("cloud_model_comparison", "E_answers.jsonl")):
        p = run_dir / sub / name
        if p.exists():
            out[sub] = diagnose(p, data)
            write_json(run_dir / sub / "posthoc_markup_diagnostic.json", out[sub])
    return out
