"""AI structuring of an employee narrative into the knowledge-card schema, plus
automatic flags (missing information, unsupported conclusions, novel specifics)
and the reviewer-support consistency check (LLM and rule-based)."""
from __future__ import annotations

import time

from . import prompts, textutil
from .llm import extract_json

LIST_KEYS = ["facts", "actions", "outcomes", "recommendations", "missing_information", "unsupported_conclusions"]
CERTAINTY = {"confirmed", "suspected", "unknown"}


def _as_text(x) -> str:
    if isinstance(x, str):
        return x.strip()
    if isinstance(x, dict):
        for k in ("text", "fact", "action", "statement", "question", "value"):
            if k in x and isinstance(x[k], str):
                return x[k].strip()
        return " ".join(str(v) for v in x.values() if isinstance(v, str)).strip()
    return str(x).strip()


def normalize_output(obj) -> dict:
    """Coerce a parsed model output to the SCHEMA structure (no content is invented)."""
    out = {"summary": "", "facts": [], "causes": [], "actions": [], "outcomes": [], "recommendations": [],
           "missing_information": [], "unsupported_conclusions": [], "metadata": {"equipment": [], "technology": []}}
    if not isinstance(obj, dict):
        return out
    s = obj.get("summary", "")
    out["summary"] = _as_text(s) if not isinstance(s, list) else " ".join(_as_text(x) for x in s)
    for k in LIST_KEYS:
        v = obj.get(k, [])
        if isinstance(v, str):
            v = [v] if v.strip() else []
        out[k] = [_as_text(x) for x in v if _as_text(x)] if isinstance(v, list) else []
    causes = obj.get("causes", [])
    if isinstance(causes, (str, dict)):
        causes = [causes]
    for c in causes if isinstance(causes, list) else []:
        if isinstance(c, dict):
            txt = _as_text(c)
            cert = str(c.get("certainty", "unknown")).strip().lower()
            if cert not in CERTAINTY:
                cert = "unknown"
        else:
            txt, cert = _as_text(c), "unknown"
        if txt:
            out["causes"].append({"text": txt, "certainty": cert})
    md = obj.get("metadata", {})
    if isinstance(md, dict):
        for k in ("equipment", "technology"):
            v = md.get(k, [])
            if isinstance(v, str):
                v = [v] if v.strip() else []
            out["metadata"][k] = [_as_text(x) for x in v if _as_text(x)] if isinstance(v, list) else []
    return out


def output_text(out: dict) -> str:
    parts = [out.get("summary", "")]
    for k in ("facts", "actions", "outcomes", "recommendations"):
        parts += out.get(k, [])
    parts += [c["text"] for c in out.get("causes", [])]
    return "\n".join(parts)


def rule_flags(out: dict, narrative: str) -> dict:
    """Automatic flags shown to the reviewer: specifics absent from the source text and
    'confirmed' causes for which the narrative contains hedging."""
    novel_numbers = sorted(textutil.numbers(output_text(out)) - textutil.numbers(narrative))
    src_latin = textutil.latin_tokens(narrative)
    novel_latin = sorted(t for t in textutil.latin_tokens(output_text(out)) if t not in src_latin)
    weakly_supported = []
    for k in ("facts", "actions", "outcomes"):
        for st in out.get(k, []):
            r = textutil.support_ratio(st, narrative)
            if r < 0.5:
                weakly_supported.append({"field": k, "text": st, "support": round(r, 2)})
    overconfident = []
    for c in out.get("causes", []):
        if c["certainty"] == "confirmed":
            sent, sc = textutil.best_sentence(c["text"], narrative)
            if sent and textutil.has_hedge(sent):
                overconfident.append({"text": c["text"], "source_sentence": sent})
    return {"novel_numbers": novel_numbers, "novel_technical_tokens": novel_latin,
            "weakly_supported_statements": weakly_supported, "confirmed_cause_with_hedged_source": overconfident}


def structure_narrative(llm, narrative: str, title: str = "", department: str = "", project: str = "",
                        max_tokens: int = 1100, meta: dict | None = None, prompt_version: str = "p1") -> dict:
    system, template = ((prompts.STRUCT_SYSTEM_P2, prompts.STRUCT_USER_P2) if prompt_version == "p2"
                        else (prompts.STRUCT_SYSTEM, prompts.STRUCT_USER))
    user = template.format(title=title or "-", department=department or "-",
                           project=project or "-", narrative=narrative)
    t0 = time.perf_counter()
    resp = llm.chat(system, user, max_tokens=max_tokens, purpose="structuring",
                    meta=dict(meta or {}, prompt_version=prompt_version))
    obj, status = extract_json(resp["response"])
    out = normalize_output(obj)
    flags = rule_flags(out, narrative)
    flags["missing_information"] = out["missing_information"]
    flags["unsupported_conclusions"] = out["unsupported_conclusions"]
    return {"output": out, "parse_status": status, "flags": flags, "seconds": time.perf_counter() - t0,
            "prompt_tokens": resp["prompt_tokens"], "generation_tokens": resp["generation_tokens"],
            "finish_reason": resp["finish_reason"]}


# ---------------------------------------------------------------- review support

def rule_consistency(statement: str, narrative: str, field: str, support_threshold: float = 0.5) -> dict:
    """Rule-based comparison of a draft statement with the narrative."""
    reasons = []
    nn = textutil.numbers(statement) - textutil.numbers(narrative)
    if nn:
        reasons.append({"rule": "number_absent_from_source", "values": sorted(nn)})
    src_latin = textutil.latin_tokens(narrative)
    nl = sorted(t for t in textutil.latin_tokens(statement) if t not in src_latin)
    if nl:
        reasons.append({"rule": "technical_token_absent_from_source", "values": nl})
    ratio = textutil.support_ratio(statement, narrative)
    if ratio < support_threshold:
        reasons.append({"rule": "low_lexical_support", "ratio": round(ratio, 2)})
    # dropped uncertainty: a causal statement asserted without hedging, while every source sentence that
    # supports it best is hedged (ties with an unhedged sentence do not raise the flag)
    causal = field == "causes" or any(w in textutil.norm(statement) for w in ("причин", "через", "бо ", "спричин"))
    if causal and not textutil.has_hedge(statement):
        st = textutil.stems(statement)
        scored = []
        for sent in textutil.sentences(narrative):
            ss = textutil.stems(sent)
            if st and ss:
                scored.append((len(st & ss) / len(st), sent))
        if scored:
            best = max(s for s, _ in scored)
            tops = [s for sc, s in scored if sc == best]
            if best >= 0.3 and all(textutil.has_hedge(s) for s in tops):
                reasons.append({"rule": "hedge_dropped", "source_sentence": tops[0]})
    return {"flagged": bool(reasons), "reasons": reasons, "support_ratio": round(ratio, 3)}


def llm_consistency(llm, statement: str, narrative: str, field: str, max_tokens: int = 120,
                    meta: dict | None = None) -> dict:
    user = prompts.CHECK_USER.format(narrative=narrative, statement=statement, field=field)
    resp = llm.chat(prompts.CHECK_SYSTEM, user, max_tokens=max_tokens, purpose="consistency_check", meta=meta)
    obj, status = extract_json(resp["response"])
    verdict = None
    if isinstance(obj, dict):
        verdict = str(obj.get("verdict", "")).strip().lower() or None
    if verdict not in ("consistent", "contradicts", "not_in_source", "certainty_changed"):
        # fall back to keyword search in the raw response (recorded as parse status)
        low = resp["response"].lower()
        verdict = next((v for v in ("contradicts", "not_in_source", "certainty_changed", "consistent") if v in low), None)
        status = status + "+keyword" if verdict else "failed"
    return {"verdict": verdict, "flagged": verdict not in (None, "consistent"), "parse_status": status,
            "seconds": resp["seconds"], "raw": resp["response"]}
