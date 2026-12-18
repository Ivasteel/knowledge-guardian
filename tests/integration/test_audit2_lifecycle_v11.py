# -*- coding: utf-8 -*-
"""Версія 1.1, другий незалежний аудит: несанкціонована публікація і повернення архівованого запису (P0), чинність
запису у всіх представленнях (P0), неповні цілі заходів і портфель (P1), еталонні значення розрахунків."""
import math

import pytest

import kg_ui_helpers as H
from kg import analytics_state as AS
from kg.management import ManagedKnowledgeGuardian
from kg.methodology import scenarios as S
from kg.roles import PermissionDenied
from kg.workflow import CHECKLIST, WorkflowError

YES = {k: "так" for k in CHECKLIST}
DRAFT = {"summary": "Прес не набирав тиск", "facts": ["тиск падав"], "causes": [], "actions": ["замінив ущільнення"],
         "outcomes": ["тиск відновився"], "recommendations": [], "missing_information": ["тиск у барах"],
         "unsupported_conclusions": [], "metadata": {"equipment": ["Гідравлічний прес"], "technology": []}}


@pytest.fixture
def kg(tmp_path):
    k = ManagedKnowledgeGuardian(tmp_path / "kg.sqlite")
    k.add_user("own", "Власник процесу", "manager", "Мех")
    k.add_user("own2", "Керівник складу", "manager", "Склад")
    k.add_user("rev", "Фахівець", "reviewer", "Мех")
    k.add_user("rev2", "Фахівець 2", "reviewer", "Мех")
    k.add_user("coord", "Координатор", "coordinator")
    k.add_user("w1", "Автор", "employee", "Мех")
    k.add_user("w2", "Колега", "employee", "Мех")
    k.add_user("x", "Працівник складу", "employee", "Склад")
    k.add_user("gone", "Звільнений керівник", "manager", "Мех", active=False)
    k.add_process("P1", "Б4 Ремонт", "Мех", "own", {"N1": 4, "N2": 4, "N3": 3, "N4": 4, "N5": 4},
                  {"F1": 3, "F2": 3, "F3": 2, "F4": 4})
    return k


def published(kg, rid="R1", access="public"):
    t = kg.assign_task("own", "w1", "Несправність гідравліки преса", department="Мех", project="Б4 Ремонт")
    s = kg.submit("w1", t, "text", "Прес не набирав тиск, замінив ущільнення гідроциліндра.")
    r = kg.create_ai_draft(s, DRAFT, {}, {"model_id": "stub"}, record_id=rid, access_level=access)
    kg.send_to_review("coord", r)
    kg.review("rev", r, YES)
    kg.owner_approve("own", r, True)
    return r


def publish_events(kg, rid):
    return kg.conn.execute("SELECT COUNT(*) n FROM audit_log WHERE action='publish' AND object_id=? AND allowed=1",
                           (rid,)).fetchone()["n"]


def denied(kg, actor, action):
    return kg.conn.execute("SELECT COUNT(*) n FROM audit_log WHERE actor_id=? AND action=? AND allowed=0",
                           (actor, action)).fetchone()["n"]


# ---------------------------------------------------------------- P0: публікація і повернення архівованого запису
def test_reproduced_scenario_archived_record_not_reactivated(kg):
    r = published(kg)
    kg.archive("coord", r)
    for actor in ("x", "w2", "rev", "rev2", "own", "own2", "coord", "gone"):
        with pytest.raises(PermissionDenied):
            kg.publish(actor, r)
        assert denied(kg, actor, "publish") >= 1, actor
    with pytest.raises(PermissionDenied):
        kg.publish("nobody", r)                        # невідома ідентичність
    assert denied(kg, "nobody", "publish") == 1
    rec = kg.record_row(r)
    assert rec["state"] == "archived" and not kg.can_view("w2", r) and publish_events(kg, r) == 1


@pytest.mark.parametrize("call", [
    lambda k, r: k.start_revision("w2", r, {"summary": "нове"}, "оновлення"),
    lambda k, r: k.start_revision("coord", r, {"summary": "нове"}, "оновлення"),
    lambda k, r: k.send_to_review("coord", r),
    lambda k, r: k.edit_draft("rev", r, {"summary": "нове"}),
    lambda k, r: k.review("rev2", r, YES),
    lambda k, r: k.owner_approve("own", r, True),
])
def test_no_alternative_path_reactivates_archived(kg, call):
    r = published(kg)
    kg.archive("coord", r)
    with pytest.raises((PermissionDenied, WorkflowError)):
        call(kg, r)
    rec = kg.record_row(r)
    assert rec["state"] == "archived" and rec["current_version"] == 1 and not kg.can_view("w2", r)


def test_negative_publication_after_successful_publication(kg):
    r = published(kg)
    due0 = kg.lifecycle(r)["review_due"]
    for actor in ("x", "w2", "w1", "rev", "own2", "coord", "gone", "nobody"):
        with pytest.raises(PermissionDenied):
            kg.publish(actor, r)
    with pytest.raises(PermissionDenied):
        kg.publish("own", r)                           # повторна публікація чинної версії власником
    assert publish_events(kg, r) == 1 and kg.lifecycle(r)["review_due"] == due0   # строк перегляду не оновлено
    with pytest.raises(WorkflowError):
        kg.publish("own", "NO-SUCH")                   # відсутній запис - контрольована помилка
    assert kg.conn.execute("SELECT COUNT(*) n FROM audit_log WHERE object_id='NO-SUCH' AND allowed=0").fetchone()["n"] == 1


def test_revision_keeps_previous_version_and_two_stage_approval(kg):
    r = published(kg)
    with pytest.raises(PermissionDenied):
        kg.start_revision("nobody", r, {}, "x")
    kg.start_revision("w2", r, {"summary": "Уточнено"}, "уточнення")
    kg.send_to_review("coord", r)
    assert kg.can_view("x", r) and kg.get_record("x", r)["version"]["version"] == 1   # попередня версія чинна
    kg.review("rev", r, YES)
    assert kg.get_record("w2", r)["version"]["version"] == 1                           # без власника - не чинна
    with pytest.raises(PermissionDenied):
        kg.owner_approve("own2", r, True)
    kg.owner_approve("own", r, True)
    assert kg.get_record("w2", r)["version"]["version"] == kg.record_row(r)["latest_version"]
    assert publish_events(kg, r) == 2


def test_employee_of_other_department_cannot_revise_restricted(kg):
    r = published(kg, access="department")
    with pytest.raises(PermissionDenied):
        kg.start_revision("x", r, {"summary": "x"}, "x")


def test_unknown_identity_is_audited(kg):
    r = published(kg)
    for call in (lambda: kg.owner_approve("ghost", r, True), lambda: kg.archive("ghost", r),
                 lambda: kg.start_revision("ghost", r, {}, "x")):
        with pytest.raises(PermissionDenied):
            call()
    assert kg.conn.execute("SELECT COUNT(*) n FROM audit_log WHERE actor_id='ghost' AND allowed=0").fetchone()["n"] == 3


# ---------------------------------------------------------------- P0: архівований запис не є чинним знанням
def test_archived_record_not_counted_anywhere(kg):
    kg.add_knowledge("K1", "Діагностика гідравліки", "P1", "Мех", (5, 5, 4), 0.2, 0.3,
                     [{"name": "Носій", "user_id": "w1", "q": 0.25}], 0.6, 0.9, False, "захід", 10)
    r = published(kg)
    kg.link_record("K1", r)
    tok = kg.qr_token(r)
    assert kg.knowledge_inventory("own")[0]["verified"] and kg.management_summary("own")["verified"] == 1
    assert kg.dashboard("own")["open_missing_information_items"] == 1
    assert kg.add_recommendation("own", "Навчити", [r])
    kg.archive("coord", r)
    assert not kg.knowledge_inventory("own")[0]["verified"]
    assert kg.management_summary("own")["verified"] == 0
    assert kg.dashboard("own")["open_missing_information_items"] == 0
    assert not kg._is_approved(r)
    with pytest.raises(WorkflowError):
        kg.add_recommendation("own", "Навчити", [r])
    assert kg.search("w2", "прес тиск ущільнення") == [] and r not in [x["record_id"] for x in kg.visible_records("w2")]
    with pytest.raises(PermissionDenied):
        kg.resolve_qr("w2", tok)
    cards, _ = H.record_cards(kg, "w2")
    assert r not in cards
    assert kg.lifecycle(r)["stage"] == 9 and r not in [x["record_id"] for x in kg.overdue_reviews()]


# ---------------------------------------------------------------- P1: неповні цілі і портфель
def addk(kg, kid, ct, at, hours=10, safety=False, q=0.25, cov=(0.2, 0.3)):
    kg.add_knowledge(kid, f"Знання {kid}", "P1", "Мех", (5, 5, 4), cov[0], cov[1], [{"name": f"Носій {kid}", "q": q}],
                     ct, at, safety, "захід", hours)


@pytest.mark.parametrize("ct,at,status", [(None, None, "missing"), (None, 0.9, "partial"), (0.8, None, "partial")])
def test_incomplete_target_has_no_effect_and_is_excluded(kg, ct, at, status):
    addk(kg, "K1", ct, at)
    addk(kg, "K2", 0.8, 0.9)
    k = {x["knowledge_id"]: x for x in kg.knowledge_inventory("own")}["K1"]
    assert k["target_missing"] and k["target_status"] == status
    assert k["calc"]["e1"] == k["calc"]["e0"] == pytest.approx(0.06)   # відтворений випадок: 0,06 не стає 0,18
    pf = kg.preservation_portfolio("own", 40)
    assert [x["knowledge_id"] for x in pf["eligible"]] == ["K2"]
    assert pf["incomplete"][0]["knowledge_id"] == "K1" and pf["incomplete"][0]["incomplete_reasons"]
    assert [x["knowledge_id"] for x in pf["selected"]] == ["K2"]


def test_target_below_current_excluded(kg):
    addk(kg, "K1", 0.1, 0.9)                           # c: 0,2 -> 0,1
    k = kg.knowledge_inventory("own")[0]
    assert k["target_below"]
    pf = kg.preservation_portfolio("own", 40)
    assert pf["eligible"] == [] and "ціль нижча за поточний стан" in pf["incomplete"][0]["incomplete_reasons"]


@pytest.mark.parametrize("kw", [dict(cov=(1.2, 0.3)), dict(cov=(0.2, -0.1)), dict(q=1.5), dict(q=-0.2),
                                dict(ct=2.0), dict(hours=-1)])
def test_invalid_inputs_rejected_before_storage(kg, kw):
    ct = kw.pop("ct", 0.8)
    with pytest.raises(ValueError):
        addk(kg, "K1", ct, 0.9, **kw)
    assert kg.knowledge_inventory("own") == []


@pytest.mark.parametrize("ct,at,hours", [(0.8, 0.9, None), (None, 0.9, 10), (0.8, None, 10), (None, None, None)])
def test_mandatory_measure_with_incomplete_data_blocks_portfolio(kg, ct, at, hours):
    addk(kg, "K1", ct, at, hours=hours, safety=True)
    addk(kg, "K2", 0.8, 0.9)
    pf = kg.preservation_portfolio("own", 100)
    assert pf["best"] is None and pf["selected"] == [] and [x["knowledge_id"] for x in pf["blocked_mandatory"]] == ["K1"]


def test_complete_mandatory_measure_still_enforced(kg):
    addk(kg, "K1", 0.8, 0.9, hours=30, safety=True)
    addk(kg, "K2", 0.8, 0.9, hours=20)
    assert kg.preservation_portfolio("own", 40)["selected"][0]["knowledge_id"] == "K1"
    assert kg.preservation_portfolio("own", 20)["best"] is None


# ---------------------------------------------------------------- P1: умови запуску, еталонні значення
def test_unconfirmed_launch_conditions_give_step_1():
    assert AS.decision_inputs({}, None)["step"] == 1
    assert AS.decision_inputs({}, False)["step"] == 1
    assert AS.decision_inputs({}, True)["step"] == 4


def test_reference_values_exact():
    e = S.econ("B", S.BASE)
    assert math.isclose(e["npv_fin"], -5766.993803939964, rel_tol=0, abs_tol=1e-6)
    assert math.isclose(e["npv_eco"], 454359.9650263815, rel_tol=0, abs_tol=1e-6)
    assert math.isclose(S.effectiveness()["irt"], 0.5892361111111111, rel_tol=0, abs_tol=1e-12)
    assert round(S.best_portfolio(40)["effect"] * 100, 1) == 25.2
    r = AS.decision_inputs({}, True)
    assert r["step"] == 4 and r["values"]["npv_fin"] == e["npv_fin"]
