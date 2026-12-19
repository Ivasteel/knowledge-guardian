# -*- coding: utf-8 -*-
"""Версія 1.1: перевірка посилань відповіді помічника в керованому режимі (kg.grounding) з керованою моделлю-заглушкою.
Перевіряє джерела, а не фактичну правильність. Шлях дослідницької версії (managed=False) не змінено."""
import json

import numpy as np
import pytest

import kg_ui_helpers as H
from kg import grounding as G
from kg.management import ManagedKnowledgeGuardian
from kg.workflow import CHECKLIST

YES = {k: "так" for k in CHECKLIST}
PARAMS = {"retrieval": {"f3_weights": [3.0, 2.0, 1.5, 1.0], "bm25_prefix_len": 6, "semantic_chunk_words": 80,
                        "depth": 30, "rrf_k": 60},
          "assistant": {"retrieval_abstain_sem": -1.0, "k": 3, "max_tokens": 100, "max_chars_per_card": 2500,
                        "relevance_check": True}}
Q = "прес не набирав тиск ущільнення"


class Emb:
    def _v(self, texts):
        out = np.zeros((len(texts), 64), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in t.lower().split():
                out[i, sum(map(ord, w[:5])) % 64] += 1
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-6)

    encode_passages = encode_queries = _v


class LLM:
    """Керована модель: relevant - відповідь перевірки доречності, answer - текст відповіді або виняток."""
    def __init__(self, answer, relevant=None):
        self.answer, self.relevant = answer, relevant

    def chat(self, system, user, max_tokens, purpose, meta=None):
        if purpose == "assistant_relevance":
            if isinstance(self.relevant, str):
                return {"response": self.relevant, "seconds": 0.0, "finish_reason": "stop"}
            return {"response": json.dumps({"relevant": self.relevant}), "seconds": 0.0, "finish_reason": "stop"}
        if isinstance(self.answer, Exception):
            raise self.answer
        return {"response": self.answer, "seconds": 0.0, "finish_reason": "stop"}


@pytest.fixture
def kg(tmp_path):
    k = ManagedKnowledgeGuardian(tmp_path / "kg.sqlite")
    for u, n, r, d in (("own", "Власник", "manager", "Мех"), ("rev", "Фахівець", "reviewer", "Мех"),
                       ("coord", "Координатор", "coordinator", None), ("w1", "Автор", "employee", "Мех"),
                       ("w2", "Колега", "employee", "Мех"), ("x", "Склад", "employee", "Склад")):
        k.add_user(u, n, r, d)
    for rid, acc in (("R-PUB", "public"), ("R-DEP", "department")):
        t = k.assign_task("own", "w1", "Гідравліка преса", department="Мех")
        s = k.submit("w1", t, "text", "Прес не набирав тиск, замінив ущільнення гідроциліндра.")
        k.create_ai_draft(s, {"summary": "Прес не набирав тиск", "facts": [], "causes": [], "actions": ["замінити ущільнення"],
                              "outcomes": [], "recommendations": [], "missing_information": [], "unsupported_conclusions": [],
                              "metadata": {"equipment": [], "technology": []}}, {}, {"model_id": "stub"},
                          record_id=rid, access_level=acc)
        k.send_to_review("coord", rid)
        k.review("rev", rid, YES)
        k.owner_approve("own", rid, True)
    return k


def ask(kg, user, llm):
    return H.live_answer(kg, llm, Emb(), user, Q, PARAMS, managed=True)


def last_audit(kg):
    return json.loads(kg.conn.execute("SELECT details FROM audit_log WHERE action='ask_assistant' "
                                      "ORDER BY event_id DESC LIMIT 1").fetchone()["details"])


def test_valid_answer_passes_with_source_check(kg):
    r = ask(kg, "w2", LLM("1. Замінити ущільнення [R-PUB]\n2. Перевірити тиск [R-DEP]", ["R-PUB", "R-DEP"]))
    assert not r["abstained"] and set(r["cited"]) == {"R-PUB", "R-DEP"} and r["grounding"]["ok"]
    assert "[R-PUB]" in r["answer"]


@pytest.mark.parametrize("answer,reason", [
    ("1. Замінити ущільнення [R-PUB]\n2. Перевірити клапан [KG-FAKE01]", "unsupported_references"),  # вигаданий запис
    ("Замінити ущільнення [R-PUB, R-404]", "unsupported_references"),                                # кілька в дужках
    ("Замінити ущільнення гідроциліндра.", "no_citation"),                                          # без посилань
    ("1. Замінити ущільнення [R-PUB]\n2. Підняти тиск до 300 бар", "uncited_recommendations"),       # пункт без джерела
    ("Див. [1]", "unsupported_references"),                                                          # не ідентифікатор запису
])
def test_unsupported_answers_abstain(kg, answer, reason):
    r = ask(kg, "w2", LLM(answer, ["R-PUB"]))
    assert r["abstained"] and r["abstain_reason"] == reason and r["cited"] == []
    assert r["answer"] == "Недостатньо затверджених знань для відповіді."   # недійсні посилання не показуються
    a = last_audit(kg)
    assert a["abstained"] and a["abstain_reason"] == reason


def test_inaccessible_source_is_not_accepted(kg):
    # користувач іншого підрозділу: R-DEP недоступний і не потрапляє в контекст; посилання на нього - відмова
    r = ask(kg, "x", LLM("1. Замінити ущільнення [R-DEP]", ["R-PUB"]))
    assert r["abstained"] and r["abstain_reason"] == "unsupported_references"
    assert "R-DEP" not in r["grounding"]["context"] and "R-DEP" in r["grounding"]["unsupported"]


def test_reference_outside_given_context_rejected(kg):
    # R-DEP доступний, але перевірка доречності передала моделі лише R-PUB: посилання на R-DEP не підтверджене
    r = ask(kg, "w2", LLM("1. Замінити ущільнення [R-DEP]", ["R-PUB"]))
    assert r["abstained"] and r["grounding"]["context"] == ["R-PUB"]


def test_irrelevant_sources_abstain(kg):
    r = ask(kg, "w2", LLM("1. Замінити ущільнення [R-PUB]", []))
    assert r["abstained"] and r["abstain_reason"] == "relevance_check"


@pytest.mark.parametrize("exc", [RuntimeError("Metal device lost"), MemoryError(), ValueError("bad tokens")])
def test_model_failure_is_controlled(kg, exc):
    r = ask(kg, "w2", LLM(exc, ["R-PUB"]))
    assert r["abstained"] and r["abstain_reason"] == "model_error" and r["cited"] == []
    assert last_audit(kg)["error"] == type(exc).__name__


def test_empty_and_malformed_responses(kg):
    r = ask(kg, "w2", LLM("   ", ["R-PUB"]))
    assert r["abstained"] and r["abstain_reason"] in ("empty_response", "model")
    # зіпсований JSON перевірки доречності: контекстом лишаються знайдені записи; відповідь з дійсним посиланням проходить
    r2 = ask(kg, "w2", LLM("1. Замінити ущільнення [R-PUB]", "не JSON"))
    assert not r2["abstained"] and r2["cited"] == ["R-PUB"]


def test_no_approved_records_gives_controlled_abstention(tmp_path):
    k = ManagedKnowledgeGuardian(tmp_path / "e.sqlite")
    k.add_user("w", "Працівник", "employee", "Мех")
    assert H.live_answer(k, LLM("x [R]"), Emb(), "w", Q, PARAMS, managed=True) is None
    assert last_audit(k)["abstain_reason"] == "no_approved_records"


def test_research_path_unchanged(kg):
    # дослідницька процедура експерименту E (managed=False) не застосовує нової перевірки
    r = H.live_answer(kg, LLM("1. Замінити ущільнення [R-PUB]\n2. Перевірити [KG-FAKE01]", ["R-PUB"]), Emb(), "w2", Q, PARAMS)
    assert "grounding" not in r and r["cited"] == ["R-PUB"] and "[KG-FAKE01]" in r["answer"]


def test_references_parser():
    assert G.references("а [R-1] б [R-2, R-3] в [увага] г [1]") == ["R-1", "R-2", "R-3", "1"]
