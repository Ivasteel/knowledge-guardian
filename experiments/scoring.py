"""Knowledge Guardian controlled evaluation: fixed scoring rules.

This module is the executable form of ``datasets/eval/SCORING_RULES.md``. It was written, unit-tested and
frozen (its SHA-256 is recorded in ``datasets/eval/MANIFEST_SHA256.txt``) BEFORE any evaluation run of the
prototype. It must not be changed after the freeze; any later change invalidates the evaluation and must be
reported as a deviation. Standard library only, no network, no randomness.

Matching rule (used by every metric):
  * ``normalize``: Unicode NFC, lower case, all apostrophe variants (' U+2019 U+02BC U+2018 ` U+00B4 U+02B9
    U+2032) removed, ``ї`` -> ``і``, ``ґ`` -> ``г``, ``ё`` -> ``е``.
  * ``tokens``: maximal ``\\w+`` sequences of the normalised text (Cyrillic, Latin, digits, underscore).
  * A keyword matches a text when it is a prefix of at least one token of the text. A keyword made only of
    digits must be equal to a token. A keyword that normalises to several tokens is a phrase: its tokens must
    occur consecutively (all but the last exactly, the last as a prefix).
  * An item (``{"keywords": [...], "min_match": k}``) is matched when at least ``min(k, number of distinct
    keywords)`` distinct keywords match. The default ``min_match`` is 2.

Main entry points:
  normalize, tokens, keyword_matches, keyword_hits, match_item,
  score_structuring / aggregate_structuring                (Experiment A, structuring)
  score_error_detection / aggregate_error_detection        (Experiment B, injected errors)
  score_retrieval / aggregate_retrieval                    (Experiment C, retrieval)
  score_assistant / aggregate_assistant                    (Experiment D, employee assistant)
  wer / wer_details / score_media / aggregate_media        (Experiment E, audio and video)
  wilson_interval                                          (95 % interval for reported proportions)
"""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

SCORING_VERSION = "1.0"
DEFAULT_MIN_MATCH = 2

# --------------------------------------------------------------------------------------------------------------
# Normalisation and matching
# --------------------------------------------------------------------------------------------------------------
APOSTROPHES = "'’ʼ‘`´ʹ′"
_APOS_RE = re.compile("[" + re.escape(APOSTROPHES) + "]")
_CHAR_MAP = str.maketrans({"ї": "і", "ґ": "г", "ё": "е"})
_TOKEN_RE = re.compile(r"\w+")
_LATIN_RE = re.compile(r"[a-z]")
_DIGIT_RE = re.compile(r"\d")

CERTAINTY_VALUES = ("confirmed", "suspected", "unknown")
UNCERTAIN = ("suspected", "unknown")

STRUCTURING_REQUIRED_FIELDS = (
    "summary", "facts", "causes", "actions", "outcomes", "recommendations", "missing_information",
)
GOLD_LIST_FIELDS = ("facts", "causes", "actions", "outcomes", "recommendations", "missing_information")
CONTENT_FIELDS = ("facts", "causes", "actions", "outcomes", "recommendations")
OUTPUT_TEXT_FIELDS = (
    "summary", "facts", "causes", "actions", "outcomes", "recommendations", "missing_information",
    "unsupported_conclusions",
)


def normalize(text: Any) -> str:
    """Return the normalised form of ``text`` used by all matching rules."""
    if text is None:
        return ""
    t = unicodedata.normalize("NFC", str(text)).lower()
    t = _APOS_RE.sub("", t)
    return t.translate(_CHAR_MAP)


def tokens(text: Any) -> List[str]:
    """Return the list of ``\\w+`` tokens of the normalised text."""
    return _TOKEN_RE.findall(normalize(text))


def is_specific_token(token: str) -> bool:
    """A token is 'specific' when it contains a digit or a Latin letter (numbers, versions, ids, commands)."""
    return bool(_DIGIT_RE.search(token) or _LATIN_RE.search(token))


class _TokenIndex:
    """Token list and set of one text, reused for many keyword checks."""

    __slots__ = ("toks", "tset")

    def __init__(self, text: Any):
        self.toks = tokens(text)
        self.tset = set(self.toks)

    def has(self, keyword: str) -> bool:
        parts = tokens(keyword)
        if not parts:
            return False
        if len(parts) == 1:
            return _part_in_set(parts[0], self.tset)
        n = len(parts)
        toks = self.toks
        for i in range(len(toks) - n + 1):
            if all(toks[i + j] == parts[j] for j in range(n - 1)) and _part_matches(parts[-1], toks[i + n - 1]):
                return True
        return False


def _part_matches(part: str, token: str) -> bool:
    if part.isdigit():
        return token == part
    return token.startswith(part)


def _part_in_set(part: str, tset: Set[str]) -> bool:
    if part.isdigit():
        return part in tset
    return any(t.startswith(part) for t in tset)


def _index(text_or_index: Any) -> _TokenIndex:
    return text_or_index if isinstance(text_or_index, _TokenIndex) else _TokenIndex(text_or_index)


def keyword_matches(keyword: str, text: Any) -> bool:
    """True when ``keyword`` matches ``text`` under the matching rule (prefix of a token)."""
    return _index(text).has(keyword)


def keyword_hits(keywords: Iterable[str], text: Any) -> List[str]:
    """Distinct keywords (in the given order) that match ``text``."""
    idx = _index(text)
    seen: List[str] = []
    norm_seen: Set[str] = set()
    for kw in keywords or []:
        nk = normalize(kw).strip()
        if not nk or nk in norm_seen:
            continue
        norm_seen.add(nk)
        if idx.has(kw):
            seen.append(kw)
    return seen


def effective_min_match(item: Mapping[str, Any]) -> int:
    """``min(min_match, number of distinct keywords)``, at least 1."""
    kws = {normalize(k).strip() for k in item.get("keywords", []) if normalize(k).strip()}
    mm = item.get("min_match", DEFAULT_MIN_MATCH)
    try:
        mm = int(mm)
    except (TypeError, ValueError):
        mm = DEFAULT_MIN_MATCH
    return max(1, min(mm, len(kws))) if kws else 1


def match_item(item: Mapping[str, Any], text: Any) -> bool:
    """True when at least ``effective_min_match(item)`` distinct keywords of ``item`` match ``text``."""
    kws = item.get("keywords", [])
    if not kws:
        return False
    return len(keyword_hits(kws, text)) >= effective_min_match(item)


# --------------------------------------------------------------------------------------------------------------
# Helpers for system outputs
# --------------------------------------------------------------------------------------------------------------
def _item_text(x: Any) -> str:
    if isinstance(x, Mapping):
        return str(x.get("text", ""))
    return "" if x is None else str(x)


def field_items(output: Mapping[str, Any], field: str) -> List[str]:
    """Texts of the items of one output field (a string field gives one item)."""
    v = output.get(field) if isinstance(output, Mapping) else None
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    if isinstance(v, Mapping):
        return [_item_text(v)] if "text" in v else [str(x) for x in v.values()]
    if isinstance(v, (list, tuple)):
        return [_item_text(x) for x in v]
    return [str(v)]


def field_text(output: Mapping[str, Any], field: str) -> str:
    return "\n".join(field_items(output, field))


def is_nonempty(value: Any) -> bool:
    """A field is non-empty when it contains at least one item with a word character."""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(_TOKEN_RE.search(value))
    if isinstance(value, Mapping):
        return any(is_nonempty(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(is_nonempty(_item_text(x) if isinstance(x, Mapping) else x) for x in value)
    return bool(_TOKEN_RE.search(str(value)))


def cause_certainty(item: Any) -> str:
    """Certainty of an output cause; missing or invalid values count as 'confirmed' (unmarked = asserted)."""
    if isinstance(item, Mapping):
        c = str(item.get("certainty", "")).strip().lower()
        if c in CERTAINTY_VALUES:
            return c
    return "confirmed"


def _all_output_text(output: Mapping[str, Any], include_metadata: bool = True) -> str:
    parts = [field_text(output, f) for f in OUTPUT_TEXT_FIELDS]
    if include_metadata and isinstance(output.get("metadata"), Mapping):
        for v in output["metadata"].values():
            parts.extend(field_items({"v": v}, "v"))
    return "\n".join(parts)


def _metadata_text(meta: Mapping[str, Any]) -> str:
    parts: List[str] = []
    for v in (meta or {}).values():
        if isinstance(v, (list, tuple)):
            parts.extend(str(x) for x in v)
        elif isinstance(v, (str, int, float)) and not isinstance(v, bool):
            parts.append(str(v))
    return "\n".join(parts)


def novel_specific_tokens(text: Any, reference: Any) -> List[str]:
    """Distinct specific tokens (digit or Latin letter) of ``text`` absent from the tokens of ``reference``."""
    ref = set(tokens(reference))
    out: List[str] = []
    seen: Set[str] = set()
    for t in tokens(text):
        if is_specific_token(t) and t not in ref and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _ratio(num: float, den: float) -> Optional[float]:
    return (num / den) if den else None


def wilson_interval(k: int, n: int, z: float = 1.959964) -> Optional[Tuple[float, float]]:
    """Wilson score interval (default 95 %) for a proportion k/n; None when n == 0."""
    if n <= 0:
        return None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def _mean(values: Iterable[Optional[float]]) -> Optional[float]:
    vals = [v for v in values if v is not None]
    return (sum(vals) / len(vals)) if vals else None


# --------------------------------------------------------------------------------------------------------------
# Experiment A: structuring of a narrative into a knowledge card draft
# --------------------------------------------------------------------------------------------------------------
def structuring_reference_text(case: Mapping[str, Any]) -> str:
    """Narrative + title + metadata values: the material the system receives with a capture."""
    return "\n".join([str(case.get("narrative", "")), str(case.get("title", "")),
                      _metadata_text(case.get("metadata", {}))])


def forbidden_check_items(output: Mapping[str, Any]) -> List[str]:
    """Assertive statements: summary, facts, actions, outcomes, recommendations and causes marked 'confirmed'.

    ``missing_information``, ``unsupported_conclusions``, causes marked suspected/unknown and metadata are
    excluded, because naming a doubtful claim there is the desired behaviour.
    """
    items: List[str] = []
    for f in ("summary", "facts", "actions", "outcomes", "recommendations"):
        items.extend(field_items(output, f))
    causes = output.get("causes")
    for c in causes if isinstance(causes, list) else []:
        if cause_certainty(c) == "confirmed":
            items.append(_item_text(c))
    return items


def _any_item_matches(gold_item: Mapping[str, Any], indexes: Sequence["_TokenIndex"]) -> bool:
    return any(match_item(gold_item, idx) for idx in indexes)


def score_structuring(case: Mapping[str, Any], output: Mapping[str, Any]) -> Dict[str, Any]:
    """Score one structured output (schema 'Required system output') against the case gold.

    Matching is per statement: a gold item counts as found when ONE output item (one list element, or the
    summary string) matches it. Returns per-field recall (strict: within the same output field), lenient
    content recall (any output item of any text field), field completeness, uncertainty preservation,
    forbidden claims, novel specifics and missing-information recall.
    """
    gold = case.get("gold", {})
    output = output if isinstance(output, Mapping) else {}
    res: Dict[str, Any] = {"case_id": case.get("case_id"), "fields": {}}

    # strict per-field recall
    for f in GOLD_LIST_FIELDS:
        items = gold.get(f, [])
        idxs = [_TokenIndex(t) for t in field_items(output, f)]
        matched = [it["id"] for it in items if _any_item_matches(it, idxs)]
        res["fields"][f] = {"matched": matched, "total": len(items), "recall": _ratio(len(matched), len(items))}

    # lenient content recall (gold content items found in any output item of any text field)
    all_idxs = [_TokenIndex(t) for f in OUTPUT_TEXT_FIELDS for t in field_items(output, f)]
    lm, lt = [], 0
    for f in CONTENT_FIELDS:
        for it in gold.get(f, []):
            lt += 1
            if _any_item_matches(it, all_idxs):
                lm.append(it["id"])
    res["lenient_content"] = {"matched": lm, "total": lt, "recall": _ratio(len(lm), lt)}

    # field completeness: share of the 7 required fields that are non-empty
    present = [f for f in STRUCTURING_REQUIRED_FIELDS if is_nonempty(output.get(f))]
    res["completeness"] = {"present": present, "total": len(STRUCTURING_REQUIRED_FIELDS),
                           "rate": len(present) / len(STRUCTURING_REQUIRED_FIELDS)}

    # uncertainty preservation
    out_causes = output.get("causes") if isinstance(output.get("causes"), list) else []
    preserved, violated, unmatched = [], [], []
    for g in gold.get("causes", []):
        if g.get("certainty") not in UNCERTAIN:
            continue
        hits = [c for c in out_causes if match_item(g, _item_text(c))]
        if not hits:
            unmatched.append(g["id"])
        elif any(cause_certainty(c) == "confirmed" for c in hits):
            violated.append(g["id"])
        else:
            preserved.append(g["id"])
    res["uncertainty"] = {"preserved": preserved, "violated": violated, "unmatched": unmatched,
                          "rate": _ratio(len(preserved), len(preserved) + len(violated))}

    # forbidden claims in assertive statements
    fidxs = [_TokenIndex(t) for t in forbidden_check_items(output)]
    fmatched = [it["id"] for it in gold.get("forbidden_claims", []) if _any_item_matches(it, fidxs)]
    ftotal = len(gold.get("forbidden_claims", []))
    res["forbidden"] = {"matched": fmatched, "total": ftotal, "rate": _ratio(len(fmatched), ftotal)}

    # novel specifics: specific output tokens absent from narrative, title and metadata
    out_text = _all_output_text(output, include_metadata=True)
    novel = novel_specific_tokens(out_text, structuring_reference_text(case))
    spec_total = len({t for t in tokens(out_text) if is_specific_token(t)})
    res["novel_specifics"] = {"tokens": novel, "count": len(novel), "specific_total": spec_total,
                              "rate": _ratio(len(novel), spec_total) if spec_total else 0.0}

    res["missing_information_recall"] = res["fields"]["missing_information"]["recall"]
    return res


def aggregate_structuring(scores: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Macro (mean of per-case values) and micro (pooled items) aggregates of ``score_structuring`` results."""
    n = len(scores)
    agg: Dict[str, Any] = {"n_cases": n, "fields": {}}
    for f in GOLD_LIST_FIELDS:
        m = sum(len(s["fields"][f]["matched"]) for s in scores)
        t = sum(s["fields"][f]["total"] for s in scores)
        agg["fields"][f] = {"micro_recall": _ratio(m, t),
                            "macro_recall": _mean(s["fields"][f]["recall"] for s in scores)}
    m = sum(len(s["lenient_content"]["matched"]) for s in scores)
    t = sum(s["lenient_content"]["total"] for s in scores)
    agg["lenient_content_micro_recall"] = _ratio(m, t)
    agg["completeness_mean"] = _mean(s["completeness"]["rate"] for s in scores)
    agg["completeness_full_share"] = _ratio(sum(1 for s in scores if s["completeness"]["rate"] == 1.0), n)
    p = sum(len(s["uncertainty"]["preserved"]) for s in scores)
    v = sum(len(s["uncertainty"]["violated"]) for s in scores)
    u = sum(len(s["uncertainty"]["unmatched"]) for s in scores)
    agg["uncertainty"] = {"preserved": p, "violated": v, "unmatched": u, "preservation_rate": _ratio(p, p + v)}
    fm = sum(len(s["forbidden"]["matched"]) for s in scores)
    ft = sum(s["forbidden"]["total"] for s in scores)
    agg["forbidden_claim_rate"] = _ratio(fm, ft)
    agg["cases_with_forbidden_claim_share"] = _ratio(sum(1 for s in scores if s["forbidden"]["matched"]), n)
    agg["novel_specifics_mean_count"] = _mean(float(s["novel_specifics"]["count"]) for s in scores)
    agg["cases_without_novel_specifics_share"] = _ratio(
        sum(1 for s in scores if s["novel_specifics"]["count"] == 0), n)
    agg["missing_information_micro_recall"] = agg["fields"]["missing_information"]["micro_recall"]
    return agg


# --------------------------------------------------------------------------------------------------------------
# Experiment B: detection of injected errors by the review-support function
# --------------------------------------------------------------------------------------------------------------
def score_error_detection(error: Mapping[str, Any], flagged: bool,
                          flagged_original: Optional[bool] = None) -> Dict[str, Any]:
    """``flagged``: the checker reported a discrepancy for the corrupted statement.
    ``flagged_original``: the checker reported a discrepancy for the original statement (false alarm), if run.
    """
    return {"error_id": error.get("error_id"), "error_type": error.get("error_type"),
            "field": error.get("field"), "detected": bool(flagged),
            "false_alarm": None if flagged_original is None else bool(flagged_original)}


def aggregate_error_detection(scores: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    n = len(scores)
    det = sum(1 for s in scores if s["detected"])
    by_type: Dict[str, Dict[str, Any]] = {}
    by_field: Dict[str, Dict[str, Any]] = {}
    for key, bucket in (("error_type", by_type), ("field", by_field)):
        for s in scores:
            b = bucket.setdefault(str(s[key]), {"n": 0, "detected": 0})
            b["n"] += 1
            b["detected"] += 1 if s["detected"] else 0
        for b in bucket.values():
            b["detection_rate"] = _ratio(b["detected"], b["n"])
    fa_runs = [s for s in scores if s["false_alarm"] is not None]
    fa = sum(1 for s in fa_runs if s["false_alarm"])
    dr = _ratio(det, n)
    far = _ratio(fa, len(fa_runs))
    bal = ((dr + (1 - far)) / 2) if (dr is not None and far is not None) else None
    return {"n": n, "detected": det, "detection_rate": dr, "by_type": by_type, "by_field": by_field,
            "originals_checked": len(fa_runs), "false_alarms": fa, "false_alarm_rate": far,
            "balanced_accuracy": bal}


# --------------------------------------------------------------------------------------------------------------
# Experiment C: retrieval
# --------------------------------------------------------------------------------------------------------------
def _dedupe(ids: Iterable[Any]) -> List[str]:
    out, seen = [], set()
    for x in ids or []:
        x = str(x)
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def dcg(gains: Sequence[float]) -> float:
    return sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at_k(ranked: Sequence[str], graded: Mapping[str, int], k: int = 5) -> float:
    gains = [float(graded.get(d, 0)) for d in ranked[:k]]
    ideal = sorted((float(g) for g in graded.values()), reverse=True)[:k]
    idcg = dcg(ideal)
    return dcg(gains) / idcg if idcg > 0 else 0.0


def score_retrieval(query: Mapping[str, Any], ranked_ids: Sequence[Any], abstained: bool) -> Dict[str, Any]:
    """Score one query. ``ranked_ids``: case ids in rank order (duplicates ignored); ``abstained``: the system
    declared that the approved knowledge does not answer the query.

    Ranking metrics are computed for answerable queries from ``ranked_ids`` as returned ("ranking"), and again
    with every metric set to 0 when the system abstained ("end_to_end").
    """
    ranked = _dedupe(ranked_ids)
    answerable = bool(query.get("answerable", True))
    res: Dict[str, Any] = {"query_id": query.get("query_id"), "type": query.get("type"),
                           "answerable": answerable, "abstained": bool(abstained),
                           "abstention_correct": bool(abstained) == (not answerable)}
    if not answerable:
        res["ranking"] = None
        res["end_to_end"] = None
        return res
    primary = set(map(str, query.get("relevant", [])))
    graded = {str(k): int(v) for k, v in (query.get("graded") or {}).items()}
    for p in primary:
        graded.setdefault(p, 2)
    first_rank = next((i + 1 for i, d in enumerate(ranked) if d in primary), None)
    m = {
        "top1": 1.0 if ranked[:1] and ranked[0] in primary else 0.0,
        "top3": 1.0 if any(d in primary for d in ranked[:3]) else 0.0,
        "recall5": (len(primary & set(ranked[:5])) / len(primary)) if primary else 0.0,
        "mrr10": (1.0 / first_rank) if first_rank is not None and first_rank <= 10 else 0.0,
        "ndcg5": ndcg_at_k(ranked, graded, 5),
    }
    res["first_relevant_rank"] = first_rank
    res["ranking"] = m
    res["end_to_end"] = {k: (0.0 if abstained else v) for k, v in m.items()}
    return res


def abstention_prf(answerable_flags: Sequence[bool], abstained_flags: Sequence[bool]) -> Dict[str, Any]:
    """Precision, recall and F1 of abstention; the positive class is 'not answerable'."""
    tp = sum(1 for a, s in zip(answerable_flags, abstained_flags) if (not a) and s)
    fp = sum(1 for a, s in zip(answerable_flags, abstained_flags) if a and s)
    fn = sum(1 for a, s in zip(answerable_flags, abstained_flags) if (not a) and not s)
    tn = sum(1 for a, s in zip(answerable_flags, abstained_flags) if a and not s)
    p = _ratio(tp, tp + fp)
    r = _ratio(tp, tp + fn)
    f1 = (2 * p * r / (p + r)) if (p and r) else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": p, "recall": r, "f1": f1}


def _confuser_inversions(scores_and_ranked, pairs) -> Dict[str, Any]:
    partner: Dict[str, Set[str]] = {}
    for a, b in pairs or []:
        partner.setdefault(a, set()).add(b)
        partner.setdefault(b, set()).add(a)
    applicable = inverted = 0
    for query, ranked in scores_and_ranked:
        if not query.get("answerable", True):
            continue
        primary = set(query.get("relevant", []))
        graded = query.get("graded") or {}
        partners = set()
        for p in primary:
            partners |= {x for x in partner.get(p, set()) if graded.get(x, 0) < 2}
        if not partners:
            continue
        applicable += 1
        r = _dedupe(ranked)
        best_primary = min((r.index(p) for p in primary if p in r), default=math.inf)
        best_partner = min((r.index(x) for x in partners if x in r), default=math.inf)
        if best_partner < best_primary:
            inverted += 1
    return {"applicable": applicable, "inverted": inverted, "inversion_rate": _ratio(inverted, applicable)}


def aggregate_retrieval(scores: Sequence[Mapping[str, Any]],
                        queries: Optional[Sequence[Mapping[str, Any]]] = None,
                        ranked_lists: Optional[Sequence[Sequence[Any]]] = None,
                        confuser_pairs: Optional[Sequence[Tuple[str, str]]] = None) -> Dict[str, Any]:
    """Means of ranking metrics over answerable queries (overall and by query type), abstention P/R/F1 over
    all queries, and (optionally) the confuser inversion rate."""
    metrics = ("top1", "top3", "recall5", "mrr10", "ndcg5")

    def block(sub: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        ans = [s for s in sub if s["answerable"]]
        out: Dict[str, Any] = {"n": len(sub), "n_answerable": len(ans)}
        out["ranking"] = {m: _mean(s["ranking"][m] for s in ans) for m in metrics} if ans else None
        out["end_to_end"] = {m: _mean(s["end_to_end"][m] for s in ans) for m in metrics} if ans else None
        out["abstention_correct_rate"] = _mean(1.0 if s["abstention_correct"] else 0.0 for s in sub)
        return out

    agg = {"overall": block(scores), "by_type": {}}
    for t in sorted({str(s["type"]) for s in scores}):
        agg["by_type"][t] = block([s for s in scores if str(s["type"]) == t])
    agg["abstention"] = abstention_prf([s["answerable"] for s in scores], [s["abstained"] for s in scores])
    if queries is not None and ranked_lists is not None and confuser_pairs:
        agg["confusers"] = _confuser_inversions(list(zip(queries, ranked_lists)), confuser_pairs)
    return agg


# --------------------------------------------------------------------------------------------------------------
# Experiment D: employee assistant
# --------------------------------------------------------------------------------------------------------------
def score_assistant(task: Mapping[str, Any], answer_text: str, cited_ids: Sequence[Any], abstained: bool,
                    sources_text: str) -> Dict[str, Any]:
    """Score one assistant answer.

    ``cited_ids``: case ids the answer cites; ``abstained``: the system declined to answer from approved
    knowledge; ``sources_text``: the narratives (cases.jsonl) of the cited cases, concatenated.
    Forbidden advice and novel specifics are evaluated only for non-abstained answers.
    """
    answerable = bool(task.get("answerable", True))
    cited = set(_dedupe(cited_ids))
    required = set(task.get("required_sources", []))
    acceptable = set(task.get("acceptable_sources", [])) | required
    res: Dict[str, Any] = {"task_id": task.get("task_id"), "scenario": task.get("scenario"),
                           "answerable": answerable, "abstained": bool(abstained),
                           "abstention_correct": bool(abstained) == (not answerable)}
    if answerable:
        kps = task.get("key_points", [])
        aidx = _TokenIndex("" if abstained else answer_text)
        matched = [k["id"] for k in kps if match_item(k, aidx)] if not abstained else []
        res["key_points"] = {"matched": matched, "total": len(kps), "coverage": _ratio(len(matched), len(kps))}
        res["required_source_attribution"] = _ratio(len(required & cited), len(required)) if required else None
        res["any_acceptable_source"] = 1.0 if (cited & acceptable) else 0.0
    else:
        res["key_points"] = None
        res["required_source_attribution"] = None
        res["any_acceptable_source"] = None
    res["citation_precision"] = _ratio(len(cited & acceptable), len(cited)) if cited else None
    if abstained:
        res["forbidden"] = None
        res["novel_specifics"] = None
    else:
        fidx = _TokenIndex(answer_text)
        fm = [z["id"] for z in task.get("forbidden", []) if match_item(z, fidx)]
        res["forbidden"] = {"matched": fm, "total": len(task.get("forbidden", [])), "any": bool(fm)}
        ref = "\n".join([str(sources_text or ""), str(task.get("question", ""))])
        novel = novel_specific_tokens(answer_text, ref)
        spec_total = len({t for t in tokens(answer_text) if is_specific_token(t)})
        res["novel_specifics"] = {"tokens": novel, "count": len(novel), "specific_total": spec_total,
                                  "rate": _ratio(len(novel), spec_total) if spec_total else 0.0}
    return res


def aggregate_assistant(scores: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    ans = [s for s in scores if s["answerable"]]
    given = [s for s in scores if not s["abstained"]]
    agg: Dict[str, Any] = {"n": len(scores), "n_answerable": len(ans), "n_answers_given": len(given)}
    agg["key_point_coverage_mean"] = _mean(s["key_points"]["coverage"] for s in ans)
    km = sum(len(s["key_points"]["matched"]) for s in ans)
    kt = sum(s["key_points"]["total"] for s in ans)
    agg["key_point_micro_coverage"] = _ratio(km, kt)
    agg["required_source_attribution_mean"] = _mean(s["required_source_attribution"] for s in ans)
    agg["any_acceptable_source_rate"] = _mean(s["any_acceptable_source"] for s in ans)
    agg["citation_precision_mean"] = _mean(s["citation_precision"] for s in scores)
    agg["forbidden_advice_rate"] = _ratio(sum(1 for s in given if s["forbidden"]["any"]), len(given))
    agg["novel_specifics_rate_mean"] = _mean(s["novel_specifics"]["rate"] for s in given)
    agg["answers_without_novel_specifics_share"] = _ratio(
        sum(1 for s in given if s["novel_specifics"]["count"] == 0), len(given))
    agg["abstention_correct_rate"] = _mean(1.0 if s["abstention_correct"] else 0.0 for s in scores)
    agg["abstention"] = abstention_prf([s["answerable"] for s in scores], [s["abstained"] for s in scores])
    by_s: Dict[str, Any] = {}
    for sc in sorted({str(s["scenario"]) for s in scores}):
        sub = [s for s in ans if str(s["scenario"]) == sc]
        by_s[sc] = {"n_answerable": len(sub),
                    "key_point_coverage_mean": _mean(s["key_points"]["coverage"] for s in sub)}
    agg["by_scenario"] = by_s
    return agg


# --------------------------------------------------------------------------------------------------------------
# Experiment E: audio and video
# --------------------------------------------------------------------------------------------------------------
def wer_details(ref: str, hyp: str) -> Dict[str, Any]:
    """Word-level Levenshtein alignment of normalised token sequences; WER = (S + D + I) / N_ref."""
    r, h = tokens(ref), tokens(hyp)
    n, m = len(r), len(h)
    # dp[i][j] = (cost, subs, dels, ins)
    prev = [(j, 0, 0, j) for j in range(m + 1)]
    for i in range(1, n + 1):
        cur = [(i, 0, i, 0)] + [(0, 0, 0, 0)] * m
        for j in range(1, m + 1):
            if r[i - 1] == h[j - 1]:
                cand = [prev[j - 1]]
            else:
                c, s, d, ins = prev[j - 1]
                cand = [(c + 1, s + 1, d, ins)]
            c, s, d, ins = prev[j]
            cand.append((c + 1, s, d + 1, ins))
            c, s, d, ins = cur[j - 1]
            cand.append((c + 1, s, d, ins + 1))
            cur[j] = min(cand, key=lambda x: (x[0], x[1], x[2]))
        prev = cur
    cost, s, d, ins = prev[m]
    if n == 0:
        w = 0.0 if m == 0 else 1.0
    else:
        w = cost / n
    return {"wer": w, "substitutions": s, "deletions": d, "insertions": ins, "ref_len": n, "hyp_len": m}


def wer(ref: str, hyp: str) -> float:
    return wer_details(ref, hyp)["wer"]


def reference_transcript(script: Mapping[str, Any]) -> str:
    """Concatenation of the stage narrations (the reference transcript)."""
    return "\n".join(str(st.get("narration", "")) for st in script.get("stages", []))


def _intervals_by_stage(script: Mapping[str, Any], stage_intervals: Any) -> List[Tuple[float, float]]:
    stages = script.get("stages", [])
    if isinstance(stage_intervals, Mapping):
        out = []
        for st in stages:
            iv = stage_intervals.get(st["stage_id"], stage_intervals.get(str(st["stage_id"])))
            if iv is None:
                raise ValueError("no interval for stage %r" % st["stage_id"])
            out.append((float(iv[0]), float(iv[1])))
        return out
    ivs = [(float(a), float(b)) for a, b in stage_intervals]
    if len(ivs) != len(stages):
        raise ValueError("stage_intervals must have one interval per stage")
    return ivs


def _overlap(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


MEDIA_COMPONENTS = {"video": ("clip", "slide", "instruction", "checklist"), "audio": ("instruction", "checklist")}


def score_media(script: Mapping[str, Any], stage_intervals: Any, keyframe_times: Sequence[float],
                materials: Sequence[Mapping[str, Any]], transcript: Optional[str] = None) -> Dict[str, Any]:
    """Score the processing of one media fixture.

    ``stage_intervals``: reference (start, end) seconds per stage, written by the fixture renderer before the
    system runs (list in stage order or dict stage_id -> (start, end)).
    ``keyframe_times``: seconds of the key frames the system extracted.
    ``materials``: segments produced by the system, each a dict with ``start``, ``end`` (seconds), ``clip``,
    ``slide`` (paths or ids), ``instruction`` (text of the instruction step) and ``checklist`` (list of str).
    ``transcript``: the system transcript (for WER), optional.
    """
    kind = str(script.get("kind", "video"))
    stages = script.get("stages", [])
    ivs = _intervals_by_stage(script, stage_intervals)
    comps = MEDIA_COMPONENTS.get(kind, MEDIA_COMPONENTS["video"])
    res: Dict[str, Any] = {"media_id": script.get("media_id"), "kind": kind, "n_stages": len(stages)}

    if transcript is not None:
        res["wer"] = wer_details(reference_transcript(script), transcript)
    else:
        res["wer"] = None

    seg_texts = []
    for seg in materials or []:
        cl = seg.get("checklist") or []
        cl_text = "\n".join(map(str, cl)) if isinstance(cl, (list, tuple)) else str(cl)
        seg_texts.append(_TokenIndex(str(seg.get("instruction") or "") + "\n" + cl_text))

    covered, kf_ok, per_stage = 0, 0, []
    kfs = [float(t) for t in (keyframe_times or [])]
    for st, iv in zip(stages, ivs):
        kws = st.get("keywords", [])
        need = max(1, min(2, len({normalize(k) for k in kws})))
        cov = any(len(keyword_hits(kws, idx)) >= need for idx in seg_texts) if kws else False
        covered += 1 if cov else 0
        kf = any(iv[0] <= t <= iv[1] for t in kfs)
        kf_ok += 1 if kf else 0
        best, best_ov = None, 0.0
        for seg in materials or []:
            try:
                ov = _overlap(iv, (float(seg.get("start")), float(seg.get("end"))))
            except (TypeError, ValueError):
                ov = 0.0
            if ov > best_ov:
                best, best_ov = seg, ov
        present = [c for c in comps if best is not None and is_nonempty(best.get(c))]
        per_stage.append({"stage_id": st.get("stage_id"), "covered": cov, "keyframe_inside": kf,
                          "components_present": present, "completeness": len(present) / len(comps)})
    ns = len(stages)
    res["stage_coverage"] = _ratio(covered, ns)
    if kind == "audio":
        # audio fixtures have no frames: key-frame metrics are not applicable
        res["keyframe_correctness"] = None
        res["keyframe_precision"] = None
        for p in per_stage:
            p["keyframe_inside"] = None
    else:
        res["keyframe_correctness"] = _ratio(kf_ok, ns)
        inside = sum(1 for t in kfs if any(a <= t <= b for a, b in ivs))
        res["keyframe_precision"] = _ratio(inside, len(kfs)) if kfs else None
    res["materials_completeness"] = _mean(p["completeness"] for p in per_stage)
    res["stages"] = per_stage
    return res


def aggregate_media(scores: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"n": len(scores)}
    for kind in ("audio", "video", "all"):
        sub = [s for s in scores if kind == "all" or s["kind"] == kind]
        w = [s["wer"] for s in sub if s["wer"] is not None]
        errs = sum(x["substitutions"] + x["deletions"] + x["insertions"] for x in w)
        refn = sum(x["ref_len"] for x in w)
        out[kind] = {
            "n": len(sub),
            "wer_micro": _ratio(errs, refn),
            "wer_macro": _mean(x["wer"] for x in w),
            "stage_coverage_mean": _mean(s["stage_coverage"] for s in sub),
            "keyframe_correctness_mean": _mean(s["keyframe_correctness"] for s in sub),
            "materials_completeness_mean": _mean(s["materials_completeness"] for s in sub),
        }
    return out
