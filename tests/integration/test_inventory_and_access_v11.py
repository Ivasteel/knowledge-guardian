# -*- coding: utf-8 -*-
"""Версія 1.1: граничні випадки переліку критичних знань і портфеля; негативні сценарії доступу
(працівник, обхід власника процесу, власник іншого підрозділу, чернетка за прямим посиланням, пошук і помічник)."""
import numpy as np
import pytest

import kg_ui_helpers as H
from kg.management import ManagedKnowledgeGuardian
from kg.roles import PermissionDenied
from kg.workflow import CHECKLIST, WorkflowError

YES = {k: "так" for k in CHECKLIST}
DRAFT = {"summary": "Прес не набирав тиск", "facts": ["тиск падав"], "causes": [], "actions": ["замінив ущільнення"],
         "outcomes": ["тиск відновився"], "recommendations": [], "missing_information": [], "unsupported_conclusions": [],
         "metadata": {"equipment": ["Гідравлічний прес"], "technology": []}}
PARAMS = {"retrieval": {"f3_weights": [3.0, 2.0, 1.5, 1.0], "bm25_prefix_len": 6, "semantic_chunk_words": 80,
                        "depth": 30, "rrf_k": 60},
          "assistant": {"retrieval_abstain_sem": -1.0, "k": 3, "max_tokens": 100, "max_chars_per_card": 2500,
                        "relevance_check": False}}


@pytest.fixture
def kg(tmp_path):
    k = ManagedKnowledgeGuardian(tmp_path / "kg.sqlite")
    k.add_user("own", "Власник процесу", "manager", "Мех")
    k.add_user("own2", "Керівник іншої дільниці", "manager", "Склад")
    k.add_user("rev", "Фахівець", "reviewer", "Мех")
    k.add_user("coord", "Координатор", "coordinator")
    k.add_user("w1", "Досвідчений працівник", "employee", "Мех")
    k.add_user("w2", "Новий працівник", "employee", "Мех")
    k.add_user("x", "Працівник складу", "employee", "Склад")
    k.add_process("P1", "Б4 Ремонт", "Мех", "own", {"N1": 4, "N2": 4, "N3": 3, "N4": 4, "N5": 4},
                  {"F1": 3, "F2": 3, "F3": 2, "F4": 4})
    return k


def make_draft(kg, rid="R1", access="public", project="Б4 Ремонт"):
    t = kg.assign_task("own", "w1", "Несправність гідравліки преса", department="Мех", project=project)
    s = kg.submit("w1", t, "text", "Прес не набирав тиск під час ходу, замінив ущільнення гідроциліндра.")
    r = kg.create_ai_draft(s, DRAFT, {}, {"model_id": "stub"}, record_id=rid, access_level=access)
    kg.send_to_review("coord", r)
    return r


def add_k(kg, kid="K1", holders=(("Носій", "w1", 0.25),), cov=(0.2, 0.3), target=(0.8, 0.9), hours=10, safety=False):
    kg.add_knowledge(kid, "Діагностика гідравліки", "P1", "Мех", (5, 5, 4), cov[0], cov[1],
                     [{"name": n, "user_id": u, "q": q} for n, u, q in holders],
                     target[0] if target else None, target[1] if target else None, safety, "захід", hours)


# ---------------------------------------------------------------- граничні випадки переліку знань
def test_empty_inventory(kg):
    assert kg.knowledge_inventory("own") == []
    pf = kg.preservation_portfolio("own", 40)
    assert pf["eligible"] == [] and pf["selected"] == [] and pf["deficits"] == []
    assert pf["best"] == {"budget": 40, "selected": [], "hours": 0, "effect": 0}   # не еталонний приклад
    s = kg.management_summary("own")
    assert s["knowledge_total"] == 0 and s["max_criticality_upper"] == 0.0


def test_no_holders_and_all_deactivated(kg):
    add_k(kg, "K1", holders=())
    add_k(kg, "K2", holders=(("Носій", "w1", 0.3), ("Носій 2", "w2", 0.2)))
    inv = {k["knowledge_id"]: k for k in kg.knowledge_inventory("own")}
    assert inv["K1"]["calc"]["deficit"] and inv["K1"]["active_holders"] == 0
    kg.deactivate_user("coord", "w1")
    kg.deactivate_user("coord", "w2")
    inv = kg.knowledge_inventory("own")
    assert all(k["calc"]["deficit"] for k in inv) and all(k["active_holders"] == 0 for k in inv)
    pf = kg.preservation_portfolio("own", 40)
    assert pf["eligible"] == [] and len(pf["deficits"]) == 2 and pf["best"]["selected"] == []
    assert kg.management_summary("own")["max_criticality_upper"] == 0.0


def test_missing_target_gives_no_assumed_effect(kg):
    add_k(kg, "K1", target=None)
    k = kg.knowledge_inventory("own")[0]
    assert k["target_missing"] and k["calc"]["e1"] == k["calc"]["e0"] and k["calc"]["IKZ1"] == k["calc"]["IKZ0"]


@pytest.mark.parametrize("qs", [(0.0,), (0.0, 0.3), (0.03,), (0.03, 0.04)])
def test_zero_and_small_departure_probabilities(kg, qs):
    # раніше: спільна подія 0,05 > min q -> виняток; тепер спільна подія не більша за min q (умова моделі)
    add_k(kg, "K1", holders=tuple((f"Носій {i}", None, q) for i, q in enumerate(qs)))
    k = kg.knowledge_inventory("own")[0]
    assert not k["calc"]["deficit"] and k["calc"]["R0"]["common_event"] <= min(qs) + 1e-12
    if min(qs) == 0:
        assert k["calc"]["IKZ0"] == 0 and k["calc"]["IKZ0_hi"] == 0


def test_mandatory_measure_exceeding_budget(kg):
    add_k(kg, "K1", safety=True, hours=50)
    add_k(kg, "K2", holders=(("Носій 2", "w2", 0.2),), hours=8)
    pf = kg.preservation_portfolio("own", 40)
    assert pf["best"] is None and pf["selected"] == [] and len(pf["mandatory"]) == 1
    assert kg.preservation_portfolio("own", 58)["best"]["hours"] == 58


def test_approval_does_not_change_risk_indicators(kg):
    add_k(kg, "K1")
    before = kg.knowledge_inventory("own")[0]
    r = make_draft(kg)
    kg.link_record("K1", r)
    kg.review("rev", r, YES)
    kg.owner_approve("own", r, True)
    after = kg.knowledge_inventory("own")[0]
    assert after["verified"] and not before["verified"]
    assert after["calc"] == before["calc"]            # затвердження не "покращує" покриття і не знижує ризик


# ---------------------------------------------------------------- негативні сценарії доступу
def test_employee_cannot_review_or_approve(kg):
    r = make_draft(kg)
    with pytest.raises(PermissionDenied):
        kg.review("w2", r, YES)
    kg.review("rev", r, YES)
    with pytest.raises(PermissionDenied):
        kg.owner_approve("w2", r, True)
    with pytest.raises(PermissionDenied):
        kg.publish("w2", r)
    assert kg.record_row(r)["current_version"] is None


def test_reviewer_cannot_bypass_process_owner(kg):
    r = make_draft(kg)
    kg.review("rev", r, YES)
    for call in (lambda: kg.owner_approve("rev", r, True), lambda: kg.publish("rev", r),
                 lambda: kg.review("rev", r, YES)):
        with pytest.raises((PermissionDenied, WorkflowError)):
            call()
    assert kg.record_row(r)["current_version"] is None
    denied = kg.conn.execute("SELECT COUNT(*) n FROM audit_log WHERE actor_id='rev' AND allowed=0").fetchone()["n"]
    assert denied >= 2                                 # спроби записано в журнал


def test_owner_of_unrelated_department_cannot_approve(kg):
    r = make_draft(kg)
    kg.review("rev", r, YES)
    assert r not in [x["record_id"] for x in kg.owner_queue("own2")]
    with pytest.raises(PermissionDenied):
        kg.owner_approve("own2", r, True)
    assert kg.owner_approve("own", r, True) == "approve"


def test_draft_not_accessible_directly(kg):
    r = make_draft(kg)
    for uid in ("w1", "w2", "x", "own", "own2"):
        with pytest.raises(PermissionDenied):
            kg.draft_for_review(uid, r)
        with pytest.raises(PermissionDenied):
            kg.get_record(uid, r)
    with pytest.raises(PermissionDenied):
        kg.draft_for_review("w2", "-")                 # як у вкладці "Проєкт" без права перегляду
    with pytest.raises(PermissionDenied):
        kg.history("w2", r)


class StubEmbedder:
    def _v(self, texts):
        out = np.zeros((len(texts), 64), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in t.lower().split():
                out[i, sum(map(ord, w[:5])) % 64] += 1
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-6)

    encode_passages = encode_queries = _v


class CitingLLM:
    """Модель, яка намагається послатися і на дозволений, і на недоступні записи."""
    def __init__(self, ids):
        self.ids = ids

    def chat(self, system, user, max_tokens, purpose, meta=None):
        return {"response": "Перевірити ущільнення " + " ".join(f"[{i}]" for i in self.ids), "seconds": 0.0,
                "finish_reason": "stop"}


def test_search_and_assistant_only_return_approved_accessible(kg):
    pub = make_draft(kg, "R-PUB")
    kg.review("rev", pub, YES)
    kg.owner_approve("own", pub, True)
    dep = make_draft(kg, "R-DEP", access="department")
    kg.review("rev", dep, YES)
    kg.owner_approve("own", dep, True)
    make_draft(kg, "R-DRAFT")                          # лише чернетка
    q = "прес не набирав тиск ущільнення"
    assert {h["record_id"] for h in kg.search("w2", q)} == {"R-PUB", "R-DEP"}
    assert {h["record_id"] for h in kg.search("x", q)} == {"R-PUB"}     # інший підрозділ
    llm = CitingLLM(["R-PUB", "R-DEP", "R-DRAFT", "R-UNKNOWN"])
    r = H.live_answer(kg, llm, StubEmbedder(), "x", q, PARAMS)
    assert r["cited"] == ["R-PUB"] and set(r["retrieved"]) <= {"R-PUB"}
    r2 = H.live_answer(kg, llm, StubEmbedder(), "w2", q, PARAMS)
    assert set(r2["cited"]) == {"R-PUB", "R-DEP"} and "R-DRAFT" not in r2["retrieved"]


def test_assistant_refuses_without_approved_evidence(kg):
    make_draft(kg, "R-DRAFT")
    assert H.live_answer(kg, CitingLLM(["R-DRAFT"]), StubEmbedder(), "w2", "прес тиск", PARAMS) is None
    assert kg.search("w2", "прес тиск") == []
    gaps = kg.conn.execute("SELECT COUNT(*) n FROM knowledge_gaps").fetchone()["n"]
    assert gaps >= 1                                    # прогалину записано для керівника
