"""Helpers to build Knowledge Guardian dataset records (scratch build tool, not part of the datasets)."""
import json
from pathlib import Path

ROOT = Path("<WORKSPACE>/"
            "07_Knowledge_Guardian/datasets")


def it(id, text, kw, mm=2):
    return {"id": id, "text": text, "keywords": kw, "min_match": mm}


def cause(id, text, certainty, kw, mm=2):
    return {"id": id, "text": text, "certainty": certainty, "keywords": kw, "min_match": mm}


def meta(author_id, author_name, active, department, project, equipment, technology, access, date):
    return {"author_id": author_id, "author_name": author_name, "author_active": active,
            "department": department, "project": project, "equipment": equipment, "technology": technology,
            "access_level": access, "date": date}


def case(case_id, domain, tags, title, md, narrative, facts, causes, actions, outcomes, recs, missing, forbidden):
    return {"case_id": case_id, "domain": domain, "scenario_tags": tags, "title": title, "metadata": md,
            "narrative": " ".join(narrative.split()),
            "gold": {"facts": facts, "causes": causes, "actions": actions, "outcomes": outcomes,
                     "recommendations": recs, "missing_information": missing, "forbidden_claims": forbidden},
            "provenance": "synthetic"}


def query(qid, text, qtype, graded, reference_answer, answer_keywords, filters=None):
    graded = dict(graded or {})
    rel = [k for k, v in graded.items() if v == 2]
    return {"query_id": qid, "text": text, "type": qtype, "relevant": rel, "graded": graded,
            "answerable": qtype != "unanswerable", "filters": filters or {},
            "reference_answer": reference_answer, "answer_keywords": answer_keywords, "provenance": "synthetic"}


def task(tid, scenario, question, required, acceptable, key_points, forbidden, answerable=True):
    acc = list(dict.fromkeys(list(required) + list(acceptable)))
    return {"task_id": tid, "scenario": scenario, "question": question, "required_sources": list(required),
            "acceptable_sources": acc, "key_points": key_points, "forbidden": forbidden,
            "answerable": answerable, "provenance": "synthetic"}


def stage(sid, title, narration, visual, checklist, keywords):
    return {"stage_id": sid, "title": title, "narration": " ".join(narration.split()), "visual": visual,
            "checklist": checklist, "keywords": keywords}


def media(mid, kind, case_id, stages):
    return {"media_id": mid, "kind": kind, "case_id": case_id, "language": "uk", "stages": stages,
            "provenance": "synthetic"}


def error(eid, case_id, field, original, corrupted, etype):
    return {"error_id": eid, "case_id": case_id, "field": field, "original": original, "corrupted": corrupted,
            "error_type": etype, "provenance": "synthetic"}


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def write_split(dirpath, cases, queries, tasks, media_rows, errors):
    d = Path(dirpath)
    write_jsonl(d / "cases.jsonl", cases)
    write_jsonl(d / "queries.jsonl", queries)
    write_jsonl(d / "assistant_tasks.jsonl", tasks)
    write_jsonl(d / "media_scripts.jsonl", media_rows)
    write_jsonl(d / "injected_errors.jsonl", errors)
