# -*- coding: utf-8 -*-
"""Перевірка посилань у відповіді помічника для керованого режиму (версія 1.1).

Заморожена процедура експерименту E (kg.assistant.answer_question) не змінюється. Цей модуль застосовується до її
результату лише в керованому режимі і перевіряє ДЖЕРЕЛА, а не фактичну правильність відповіді:
- кожне посилання в тексті відповіді має вказувати на запис, переданий моделі як контекст; контекст складається
  лише із затверджених чинних записів, доступних користувачеві;
- відповідь без жодного дійсного посилання не показується;
- кожен пункт переліку (рекомендація чи дія) має містити дійсне посилання;
- збій моделі чи порожня відповідь дають контрольовану відмову.
У разі порушення показується відмова з причиною, а не текст із недійсними посиланнями. Успішна перевірка означає
лише, що використано дозволені джерела; вона не гарантує, що зміст відповіді правильно їх передає.
"""
from __future__ import annotations

import re

from . import prompts

BRACKET = re.compile(r"\[([^\]\n]{1,120})\]")
ID_LIKE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]*$")
LIST_ITEM = re.compile(r"^\s*(?:\d+[.)]|[-•*])\s+\S")

REASONS_UK = {
    "retrieval": "пошук не знайшов достатньо подібних затверджених записів",
    "relevance_check": "серед знайдених записів немає доречних для запитання",
    "model": "модель повідомила, що затверджених знань недостатньо",
    "unsupported_references": "відповідь містила посилання на записи, яких не було серед дозволених джерел",
    "no_citation": "відповідь не мала жодного посилання на затверджений запис",
    "uncited_recommendations": "частина рекомендацій не мала посилання на затверджений запис",
    "context_not_authorized": "контекст містив запис, недоступний користувачеві",
    "empty_response": "модель повернула порожню відповідь",
    "model_error": "збій локальної моделі",
}


def references(answer: str) -> list[str]:
    """Усі ідентифікатори в квадратних дужках (зокрема кілька через кому в одних дужках), у порядку появи."""
    out = []
    for m in BRACKET.finditer(answer or ""):
        for part in re.split(r"[,;\s]+", m.group(1)):
            part = part.strip()
            if part and ID_LIKE.match(part) and part not in out:
                out.append(part)
    return out


def context_ids(result: dict) -> list[str]:
    """Записи, передані моделі: доречні за перевіркою доречності або всі знайдені, якщо її не було чи вона не
    повернула придатного списку (так працює answer_question)."""
    rel = result.get("relevance") or {}
    if rel.get("relevant") is not None:
        return list(rel["relevant"])
    return list(result.get("retrieved") or [])


def check(answer: str, ctx: list[str], allowed: set[str]) -> dict:
    refs = references(answer)
    unsupported = [r for r in refs if r not in ctx]
    valid = [r for r in refs if r in ctx]
    uncited = [ln.strip() for ln in (answer or "").splitlines()
               if LIST_ITEM.match(ln) and not any(r in ctx for r in references(ln))]
    reason = None
    if any(c not in allowed for c in ctx):
        reason = "context_not_authorized"
    elif unsupported:
        reason = "unsupported_references"
    elif not valid:
        reason = "no_citation"
    elif uncited:
        reason = "uncited_recommendations"
    return {"references": refs, "valid": valid, "unsupported": unsupported, "uncited_items": uncited[:10],
            "context": ctx, "ok": reason is None, "reason": reason}


def ground(result: dict, allowed: set[str]) -> dict:
    """Застосовує перевірку до результату answer_question. Повертає новий словник із полями grounding і
    abstain_reason; у разі відмови текст відповіді замінено стандартною відмовою, посилань немає."""
    r = dict(result)
    if r.get("abstained"):
        r["abstain_reason"] = r.get("abstained_by") or "model"
        r["grounding"] = {"ok": False, "reason": r["abstain_reason"], "references": references(r.get("answer", "")),
                          "valid": [], "unsupported": [], "uncited_items": [], "context": context_ids(r)}
        r["cited"] = []
        return r
    if not (r.get("answer") or "").strip():
        g = {"ok": False, "reason": "empty_response", "references": [], "valid": [], "unsupported": [],
             "uncited_items": [], "context": context_ids(r)}
    else:
        g = check(r["answer"], context_ids(r), allowed)
    r["grounding"] = g
    if g["ok"]:
        r["cited"] = g["valid"]
        r["abstain_reason"] = None
    else:
        r.update({"answer": prompts.ABSTAIN_TEXT, "abstained": True, "abstained_by": "grounding",
                  "abstain_reason": g["reason"], "cited": [], "commands": []})
    return r


def model_failure(exc: Exception, retrieved=None) -> dict:
    return {"answer": prompts.ABSTAIN_TEXT, "abstained": True, "abstained_by": "model_error",
            "abstain_reason": "model_error", "error": type(exc).__name__, "retrieved": list(retrieved or []),
            "signals": {"sem_top1": float("nan"), "bm25_top1": float("nan")}, "cited": [], "seconds": 0.0,
            "llm_seconds": 0.0, "commands": [], "relevance": None,
            "grounding": {"ok": False, "reason": "model_error", "references": [], "valid": [], "unsupported": [],
                          "uncited_items": [], "context": []}}
