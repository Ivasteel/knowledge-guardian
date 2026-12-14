"""Employee assistant: grounded answers from approved knowledge only, citing
record ids, abstaining when retrieval or the model finds no sufficient knowledge.
Generated commands are shown as text with a warning and never executed."""
from __future__ import annotations

import re
import time

from . import prompts
from .llm import extract_json
from .safety import mark_commands

CITE_RE = re.compile(r"\[([A-Za-z0-9][A-Za-z0-9_\-]*?)\]")


def format_context(cards: list[dict], max_chars_per_card: int = 1800) -> str:
    blocks = []
    for c in cards:
        body = c["text"]
        if len(body) > max_chars_per_card:
            body = body[:max_chars_per_card] + " ..."
        blocks.append(f"[{c['id']}] {c.get('title', '')}\n{body}")
    return "\n\n".join(blocks)


def cited_ids(answer: str, known_ids) -> list[str]:
    known = set(known_ids)
    out = []
    for m in CITE_RE.finditer(answer or ""):
        for part in re.split(r"[,;\s]+", m.group(1)):
            if part in known and part not in out:
                out.append(part)
    # also accept comma-separated ids inside one bracket
    for m in re.finditer(r"\[([^\]]+)\]", answer or ""):
        for part in re.split(r"[,;\s]+", m.group(1)):
            part = part.strip()
            if part in known and part not in out:
                out.append(part)
    return out


RELEVANT_RE = re.compile(r"доречні записи\s*:\s*([^\n]*)", re.IGNORECASE)


def is_abstention(answer: str) -> bool:
    a = (answer or "").lower()
    m = RELEVANT_RE.search(a)
    if m and m.group(1).strip().strip(".").startswith("немає"):
        return True
    return "недостатньо затверджених знань" in a and len(CITE_RE.findall(answer or "")) == 0


def relevance_check(llm, question, cards, meta=None, max_tokens=80):
    digest = "\n".join(f"[{c['id']}] {c.get('title', '')}. {c.get('digest', c['text'][:300])}" for c in cards)
    resp = llm.chat(prompts.ASSIST_REL_SYSTEM, prompts.ASSIST_REL_USER.format(question=question, digest=digest),
                    max_tokens=max_tokens, purpose="assistant_relevance", meta=meta)
    obj, status = extract_json(resp["response"])
    known = [c["id"] for c in cards]
    rel = None
    if isinstance(obj, dict) and isinstance(obj.get("relevant"), list):
        rel = [str(x).strip("[] ") for x in obj["relevant"]]
        rel = [x for x in known if x in rel]
    return {"relevant": rel, "parse_status": status, "seconds": resp["seconds"], "raw": resp["response"]}


def answer_question(llm, retriever, cards_by_id: dict, question: str, k: int = 3,
                    filters=None, max_tokens: int = 450, meta=None, max_chars_per_card: int = 1800,
                    relevance: bool = False) -> dict:
    t0 = time.perf_counter()
    r = retriever.search(question, k=k, filters=filters)
    ids = [d for d, _ in r["results"]][:k]
    if r["abstain"] or not ids:
        return {"answer": prompts.ABSTAIN_TEXT, "abstained": True, "abstained_by": "retrieval",
                "retrieved": ids, "signals": r["signals"], "cited": [], "seconds": time.perf_counter() - t0,
                "llm_seconds": 0.0, "commands": [], "relevance": None}
    cards = [cards_by_id[i] for i in ids]
    rel = None
    if relevance:
        rel = relevance_check(llm, question, cards, meta=meta)
        if rel["relevant"] is not None:
            if not rel["relevant"]:
                return {"answer": prompts.ABSTAIN_TEXT, "abstained": True, "abstained_by": "relevance_check",
                        "retrieved": ids, "signals": r["signals"], "cited": [], "seconds": time.perf_counter() - t0,
                        "llm_seconds": rel["seconds"], "commands": [], "relevance": rel}
            cards = [cards_by_id[i] for i in rel["relevant"]]
    user = prompts.ASSIST_USER.format(question=question, context=format_context(cards, max_chars_per_card))
    resp = llm.chat(prompts.ASSIST_SYSTEM, user, max_tokens=max_tokens, purpose="assistant", meta=meta)
    ans = resp["response"].strip()
    abst = is_abstention(ans)
    marked = mark_commands(ans)
    return {"answer": ans, "abstained": abst, "abstained_by": "model" if abst else None,
            "retrieved": ids, "signals": r["signals"], "cited": [] if abst else cited_ids(ans, ids),
            "seconds": time.perf_counter() - t0, "llm_seconds": resp["seconds"] + (rel["seconds"] if rel else 0.0),
            "commands": marked["commands"], "finish_reason": resp["finish_reason"], "relevance": rel}
