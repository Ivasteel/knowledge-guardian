# -*- coding: utf-8 -*-
"""Версія 1.1: двоетапне затвердження (фахівець і власник процесу), життєвий цикл, показники критичних знань."""
import sqlite3

import pytest

from kg.management import ManagedKnowledgeGuardian, seed_reference_enterprise_b
from kg.roles import PermissionDenied
from kg.workflow import CHECKLIST, KnowledgeGuardian, WorkflowError

YES = {k: "так" for k in CHECKLIST}
DRAFT = {"summary": "Прес не набирав тиск", "facts": ["тиск падав до 120 бар"],
         "causes": [{"text": "зношене ущільнення", "certainty": "suspected"}], "actions": ["замінив ущільнення"],
         "outcomes": ["тиск відновився"], "recommendations": ["перевіряти ущільнення"], "missing_information": [],
         "unsupported_conclusions": [], "metadata": {"equipment": ["Гідравлічний прес"], "technology": []}}
MODEL = {"model_id": "test-model", "revision": "0"}


@pytest.fixture
def kg(tmp_path):
    k = ManagedKnowledgeGuardian(tmp_path / "kg.sqlite")
    k.add_user("own", "Власник процесу", "manager", "Мех")
    k.add_user("own2", "Керівник іншої дільниці", "manager", "Інша")
    k.add_user("rev", "Фахівець", "reviewer", "Мех")
    k.add_user("coord", "Координатор", "coordinator")
    k.add_user("w1", "Досвідчений працівник", "employee", "Мех")
    k.add_user("w2", "Новий працівник", "employee", "Мех")
    return k


def draft(kg, rid="R1"):
    t = kg.assign_task("own", "w1", "Несправність гідравліки преса", department="Мех", project="Б4 Ремонт")
    s = kg.submit("w1", t, "audio", "Прес не набирав тиск, я замінив ущільнення.")
    r = kg.create_ai_draft(s, DRAFT, {}, MODEL, record_id=rid)
    kg.send_to_review("kg_system", r)
    return t, r


def test_expert_approval_alone_does_not_publish(kg):
    t, r = draft(kg)
    assert kg.review("rev", r, YES) == "approve"
    assert kg.record_row(r)["current_version"] is None
    with pytest.raises(PermissionDenied):
        kg.get_record("w2", r)                                   # ще не чинне
    with pytest.raises(PermissionDenied):
        kg.publish("rev", r)                                     # публікація без власника процесу заблокована
    with pytest.raises(PermissionDenied):
        kg.review("rev", r, YES)                                 # повторна перевірка тієї самої версії
    assert kg.lifecycle(r)["stage"] == 6
    assert [x["record_id"] for x in kg.owner_queue("own")] == [r]
    assert kg.owner_queue("own2") == []


def test_owner_approval_publishes_and_is_append_only(kg):
    t, r = draft(kg)
    kg.review("rev", r, YES)
    with pytest.raises(PermissionDenied):
        kg.owner_approve("own2", r, True)                        # не власник процесу
    with pytest.raises(PermissionDenied):
        kg.owner_approve("rev", r, True)                         # фахівець не замінює власника
    assert kg.owner_approve("own", r, True, "Затверджено") == "approve"
    assert kg.get_record("w2", r)["version"]["version"] == 1
    assert kg.tasks()[0]["status"] == "done"
    lc = kg.lifecycle(r)
    assert lc["stage"] == 8 and lc["review_due"]                  # переглянуто іншим працівником
    with pytest.raises((PermissionDenied, WorkflowError)):
        kg.owner_approve("own", r, True)                         # повторне рішення щодо чинної версії
    with pytest.raises(sqlite3.DatabaseError):
        kg.conn.execute("DELETE FROM owner_approvals")
    kg.conn.rollback()
    acts = [e["action"] for e in kg.conn.execute("SELECT action FROM audit_log ORDER BY event_id")]
    assert acts.index("expert_verified") < acts.index("owner_approve") < acts.index("publish")


def test_owner_cannot_skip_expert_review(kg):
    t, r = draft(kg)
    with pytest.raises(PermissionDenied):
        kg.owner_approve("own", r, True)
    assert kg.record_row(r)["current_version"] is None


def test_owner_return_sends_back(kg):
    t, r = draft(kg)
    kg.review("rev", r, YES)
    assert kg.owner_approve("own", r, False, "Уточнити тиск спрацювання") == "return"
    assert kg.record_row(r)["state"] == "draft"
    assert kg.lifecycle(r)["stage"] == 4


def test_research_version_behaviour_unchanged(tmp_path):
    k = KnowledgeGuardian(tmp_path / "v10.sqlite")
    k.add_user("m", "К", "manager", "D")
    k.add_user("r", "Ф", "reviewer", "D")
    k.add_user("e", "П", "employee", "D")
    tid = k.assign_task("m", "e", "Т", department="D")
    s = k.submit("e", tid, "text", "текст")
    rid = k.create_ai_draft(s, DRAFT, {}, MODEL)
    k.send_to_review("kg_system", rid)
    assert k.review("r", rid, YES) == "approve"
    assert k.record_row(rid)["current_version"] == 1             # 1.0: схвалення фахівцем публікує


def test_inventory_portfolio_and_deactivation(kg):
    holders = {1: [("Носій 1", "w1"), ("Носій 2", None)], 2: [("Петро (умовний)", "w1")], 3: [("Н3", None), ("Н4", None), ("Н5", None)],
               4: [("Н6", None), ("Н7", None)], 5: [("Н8", None)], 6: []}
    seed_reference_enterprise_b(kg, {"Мех": "own"}, holders, "Мех")
    inv = {k["knowledge_id"]: k for k in kg.knowledge_inventory("own")}
    assert round(inv["K-B2"]["calc"]["IKZ0"] * 100, 1) == 22.9 and inv["K-B6"]["calc"]["deficit"]
    pf = kg.preservation_portfolio("own", 40)
    assert round(pf["best"]["effect"] * 100, 1) == 25.2
    assert [k["knowledge_id"] for k in pf["deficits"]] == ["K-B6"]
    procs = {p["process_id"]: p for p in kg.processes("own")}
    assert procs["P-B5"]["quadrant"] == "першочерговий" and procs["P-B2"]["quadrant"] == "обов’язковий захист"
    with pytest.raises(PermissionDenied):
        kg.knowledge_inventory("w2")                             # працівник не бачить управлінських показників
    s = kg.management_summary("own")
    assert s["knowledge_total"] == 6 and s["single_holder"] == 2 and s["deficits"] == 1
    # після деактивації досвідченого працівника знання про гідравліку преса стає наявним дефіцитом
    kg.deactivate_user("coord", "w1")
    inv2 = {k["knowledge_id"]: k for k in kg.knowledge_inventory("own")}
    assert inv2["K-B2"]["calc"]["deficit"] and inv2["K-B1"]["active_holders"] == 1
    assert kg.management_summary("own")["deficits"] == 2
