"""Corpora for retrieval and assistant experiments (the cases as approved records)."""
from __future__ import annotations


def _meta(case):
    m = dict(case.get("metadata", {}))
    m["domain"] = case.get("domain")
    m["scenario_tags"] = case.get("scenario_tags", [])
    return m


def _meta_text(case):
    m = case.get("metadata", {})
    return " ".join([m.get("department", "") or "", m.get("project", "") or "", " ".join(m.get("equipment", []) or []),
                     " ".join(m.get("technology", []) or []), m.get("author_name", "") or ""])


def raw_docs(cases):
    """Raw texts (title + narrative), as in conventional document storage."""
    return [{"id": c["case_id"], "title": c.get("title", ""), "text": c.get("title", "") + "\n" + c["narrative"],
             "fields": {"title": c.get("title", ""), "body": c["narrative"]}, "meta": _meta(c)} for c in cases]


def structured_text(out: dict) -> str:
    parts = [out.get("summary", "")]
    for k in ("facts", "actions", "outcomes", "recommendations"):
        parts += out.get(k, [])
    parts += [c["text"] for c in out.get("causes", [])]
    return "\n".join(p for p in parts if p)


def card_docs(cases, outputs: dict, include_narrative=True):
    """Approved knowledge cards: structured fields (+ the source narrative)."""
    docs = []
    for c in cases:
        o = outputs.get(c["case_id"], {})
        st = structured_text(o)
        text = c.get("title", "") + "\n" + st + (("\n" + c["narrative"]) if include_narrative else "")
        docs.append({"id": c["case_id"], "title": c.get("title", ""), "text": text,
                     "fields": {"title": c.get("title", ""), "meta": _meta_text(c), "fields": st,
                                "body": c["narrative"]},
                     "meta": _meta(c), "structured": o})
    return docs


def assistant_card(case, out: dict, include_narrative: bool, max_narrative_chars: int = 2500) -> dict:
    """Text of an approved card as given to the assistant (uncertain causes keep their label)."""
    lines = []
    if out.get("summary"):
        lines.append("Суть: " + out["summary"])
    for k, label in (("facts", "Факти"), ("actions", "Дії"), ("outcomes", "Результат"),
                     ("recommendations", "Поради")):
        if out.get(k):
            lines.append(label + ": " + " ".join(out[k]))
    labels = {"confirmed": "підтверджено", "suspected": "припущення", "unknown": "не встановлено"}
    if out.get("causes"):
        lines.append("Причини: " + " ".join(f"{c['text']} ({labels.get(c['certainty'], c['certainty'])})."
                                            for c in out["causes"]))
    if include_narrative:
        lines.append("Вихідний опис працівника: " + case["narrative"][:max_narrative_chars])
    m = case.get("metadata", {})
    lines.append(f"Підрозділ: {m.get('department', '')}; проєкт: {m.get('project', '')}; "
                 f"обладнання: {', '.join(m.get('equipment', []) or [])}; технології: {', '.join(m.get('technology', []) or [])}")
    return {"id": case["case_id"], "title": case.get("title", ""), "text": "\n".join(lines),
            "digest": (out.get("summary") or case["narrative"][:300])}
