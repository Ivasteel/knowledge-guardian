import scoring as S
from kg import structuring

NARR = ("Ну, у четвер упав нічний ETL, таблиця orders сканувалася повністю. Мабуть, бракує індексу на updated_at, "
        "але я не перевіряв. Я додав індекс, і завантаження стало тривати годину замість трьох.")


def test_normalize_output_schema():
    raw = {"summary": "s", "facts": "один факт", "causes": [{"text": "c", "certainty": "MAYBE"}, "інша"],
           "actions": [{"text": "a"}], "metadata": {"equipment": "станок"}}
    out = structuring.normalize_output(raw)
    assert out["facts"] == ["один факт"]
    assert out["causes"][0]["certainty"] == "unknown" and out["causes"][1] == {"text": "інша", "certainty": "unknown"}
    assert out["actions"] == ["a"] and out["metadata"]["equipment"] == ["станок"]
    for f in S.STRUCTURING_REQUIRED_FIELDS:
        assert f in out


def test_rule_flags_novel_numbers_and_overconfidence():
    out = structuring.normalize_output({"summary": "ETL впав о 5:00", "facts": ["таблиця orders"],
                                        "causes": [{"text": "бракує індексу на updated_at", "certainty": "confirmed"}]})
    fl = structuring.rule_flags(out, NARR)
    assert "5" in fl["novel_numbers"] or "5:00" in str(fl["novel_numbers"])
    assert fl["confirmed_cause_with_hedged_source"]


def test_rule_consistency():
    ok = structuring.rule_consistency("Я додав індекс на updated_at", NARR, "actions")
    assert not ok["flagged"]
    wrong = structuring.rule_consistency("Завантаження тривало сім годин, індекс на created_at", NARR, "facts")
    assert wrong["flagged"]
    dropped = structuring.rule_consistency("Причина: бракує індексу на updated_at", NARR, "causes")
    assert any(r["rule"] == "hedge_dropped" for r in dropped["reasons"])
