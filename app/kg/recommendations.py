"""Improvement recommendations from accumulated approved experience.

The model only proposes; a recommendation becomes an improvement measure only by a
manager's decision (KnowledgeGuardian.decide_recommendation)."""
from __future__ import annotations

from . import prompts
from .llm import extract_json


def cards_digest(cards: list[dict], max_chars=420) -> str:
    out = []
    for c in cards:
        recs = "; ".join(c.get("recommendations", [])[:3])
        summ = (c.get("summary") or "")[:max_chars]
        out.append(f"[{c['id']}] {c.get('title', '')}. {summ} Поради: {recs or '-'}")
    return "\n".join(out)


def propose(llm, cards: list[dict], n=5, max_tokens=900, meta=None) -> dict:
    user = prompts.REC_USER.format(cards=cards_digest(cards), n=n)
    resp = llm.chat(prompts.REC_SYSTEM, user, max_tokens=max_tokens, purpose="recommendations", meta=meta)
    obj, status = extract_json(resp["response"])
    raw = obj.get("recommendations", []) if isinstance(obj, dict) else (obj if isinstance(obj, list) else [])
    known = {c["id"] for c in cards}
    recs = []
    for r in raw:
        if not isinstance(r, dict) or not str(r.get("text", "")).strip():
            continue
        basis = [str(b).strip("[] ") for b in (r.get("basis") or []) if str(b).strip()]
        recs.append({"text": str(r["text"]).strip(), "rationale": str(r.get("rationale", "")).strip(),
                     "basis": basis, "valid_basis": [b for b in basis if b in known],
                     "invalid_basis": [b for b in basis if b not in known]})
    return {"recommendations": recs, "parse_status": status, "seconds": resp["seconds"], "raw": resp["response"]}
