"""Integration test of the managerial workflow in the core layer (no model needed:
the structured draft is a fixed test object)."""
import sqlite3

import pytest

from kg.roles import PermissionDenied
from kg.workflow import CHECKLIST, KnowledgeGuardian, WorkflowError

YES = {k: "так" for k in CHECKLIST}
DRAFT = {"summary": "Сервіс не бачив redis", "facts": ["API не знаходив хост redis"],
         "causes": [{"text": "різні мережі", "certainty": "suspected"}], "actions": ["додав redis у мережу backend"],
         "outcomes": ["запрацювало"], "recommendations": ["перевіряти мережі"], "missing_information": ["які версії?"],
         "unsupported_conclusions": [], "metadata": {"equipment": [], "technology": ["Redis"]}}
MODEL = {"model_id": "test-model", "revision": "0"}


@pytest.fixture
def kg(tmp_path):
    k = KnowledgeGuardian(tmp_path / "kg.sqlite")
    k.add_user("m1", "Керівник", "manager", "D1")
    k.add_user("r1", "Фахівець", "reviewer", "D1")
    k.add_user("c1", "Координатор", "coordinator")
    k.add_user("e1", "Автор", "employee", "D1")
    k.add_user("e2", "Колега", "employee", "D1")
    k.add_user("x1", "Сторонній", "employee", "D2")
    return k


def make_record(kg, access="department", rid="R1"):
    t = kg.assign_task("m1", "e1", "Redis і мережі", department="D1", project="P")
    s = kg.submit("e1", t, "text", "Ну, redis не бачився, я додав його в мережу backend.", source_case_id="TEST-1")
    r = kg.create_ai_draft(s, DRAFT, {"missing_information": ["які версії?"]}, MODEL, access_level=access, record_id=rid)
    return t, s, r


def test_full_lifecycle(kg, tmp_path):
    t, s, r = make_record(kg)
    with pytest.raises(PermissionDenied):
        kg.get_record("e2", r)                       # AI draft hidden
    with pytest.raises(PermissionDenied):
        kg.draft_for_review("e2", r)
    with pytest.raises(PermissionDenied):
        kg.submit("e2", t, "text", "не мій")         # only the assignee submits
    kg.send_to_review("c1", r)
    with pytest.raises(PermissionDenied):
        kg.publish("c1", r)                           # publication without review blocked
    with pytest.raises(PermissionDenied):
        kg.review("e1", r, YES)                       # employee cannot approve
    with pytest.raises(WorkflowError):
        kg.review("r1", r, {"practice": "так"})       # incomplete checklist
    assert kg.review("r1", r, YES | {"safety": "доопрацювати"}) == "rework"
    v2 = kg.edit_draft("r1", r, {"safety": "Зупинити роботу і викликати фахівця"})
    assert v2 == 2
    kg.send_to_review("c1", r)
    assert kg.review("r1", r, YES) == "approve"
    rec = kg.get_record("e2", r)
    assert rec["version"]["version"] == 2 and "safety" not in rec["version"]["ai_fields"]
    assert kg.can_view("x1", r) is False               # department level
    assert [h["record_id"] for h in kg.search("e2", "redis мережа")] == [r]
    assert kg.search("x1", "redis мережа") == []
    # revision keeps the current version visible until re-approval
    v3 = kg.start_revision("r1", r, {"recommendations": ["перевіряти мережі і DNS"]}, "перегляд")
    assert kg.get_record("e2", r)["version"]["version"] == 2
    kg.send_to_review("c1", r)
    kg.review("r1", r, YES)
    assert kg.get_record("e2", r)["version"]["version"] == v3
    hist = kg.history("e2", r)
    assert [h["version"] for h in hist] == [2, 3]
    tok = kg.qr_token(r)
    assert kg.resolve_qr("e2", tok)["version"]["version"] == v3
    # immutability and append-only audit
    with pytest.raises(sqlite3.DatabaseError):
        kg.conn.execute("UPDATE record_versions SET content_json='{}' WHERE record_id=? AND version=2", (r,))
    kg.conn.rollback()
    with pytest.raises(sqlite3.DatabaseError):
        kg.conn.execute("DELETE FROM audit_log")
    kg.conn.rollback()
    assert kg.conn.execute("SELECT COUNT(*) FROM audit_log WHERE allowed=0").fetchone()[0] >= 4


def test_deactivation_continuity(kg):
    _, _, r = make_record(kg, access="public")
    kg.send_to_review("c1", r)
    kg.review("r1", r, YES)
    with pytest.raises(PermissionDenied):
        kg.deactivate_user("e2", "e1")
    kg.deactivate_user("c1", "e1")
    with pytest.raises(PermissionDenied):
        kg.search("e1", "redis")
    assert kg.get_record("x1", r)["author_active"] is False
    assert [h["record_id"] for h in kg.search("x1", "redis")] == [r]
    assert kg.resolve_qr("x1", kg.qr_token(r))["version"]["status"] == "approved"


def test_restricted_access(kg):
    _, _, r = make_record(kg, access="restricted")
    kg.send_to_review("c1", r)
    kg.review("r1", r, YES)
    assert kg.can_view("e1", r) and kg.can_view("m1", r) and kg.can_view("c1", r)
    assert not kg.can_view("e2", r) and not kg.can_view("x1", r)


def test_recommendations_only_manager(kg):
    _, _, r = make_record(kg, access="public")
    kg.send_to_review("c1", r)
    kg.review("r1", r, YES)
    with pytest.raises(WorkflowError):
        kg.add_recommendation("kg_system", "без підстав", ["NOPE"])
    rec = kg.add_recommendation("kg_system", "Додати перевірку мереж у чек-лист", [r, "NOPE"])
    assert kg.recommendations()[0]["basis_records"] == [r]
    for u in ("e1", "r1", "c1"):
        with pytest.raises(PermissionDenied):
            kg.decide_recommendation(u, rec, True, "так")
    mid = kg.decide_recommendation("m1", rec, True, "Прийнято", owner_id="r1", due_date="2027-01-01")
    assert mid and kg.measures()[0]["rec_id"] == rec
    with pytest.raises(WorkflowError):
        kg.decide_recommendation("m1", rec, False, "повторно")


def test_reviewer_cannot_review_own(kg):
    kg.add_user("r2", "Фахівець-автор", "reviewer", "D1")
    t = kg.assign_task("m1", "e1", "x")
    # a reviewer who is the author of a record may not approve it
    s = kg.submit("e1", t, "text", "текст")
    r = kg.create_ai_draft(s, DRAFT, {}, MODEL, record_id="R9")
    kg.conn.execute("UPDATE records SET author_id='r2' WHERE record_id='R9'")
    kg.conn.commit()
    kg.send_to_review("c1", r)
    with pytest.raises(PermissionDenied):
        kg.review("r2", r, YES)
