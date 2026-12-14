from kg import textutil
from kg.llm import extract_json


def test_tokens_numbers_hedges():
    t = "Мабуть, причина в індексі updated_at; час 3,5 години, docker-compose v2."
    assert "updated_at" in textutil.tokens(t)
    assert textutil.numbers(t) == {"3.5", "2"} or "3.5" in textutil.numbers(t)
    assert textutil.has_hedge(t)
    assert not textutil.has_hedge("Причину підтвердили логи.")
    assert "docker-compose" in textutil.latin_tokens(t)


def test_support_ratio():
    src = "Ми перезапустили сервіс і перевірили журнал помилок."
    assert textutil.support_ratio("перезапустили сервіс", src) == 1.0
    assert textutil.support_ratio("замінили материнську плату", src) < 0.5


def test_extract_json_variants():
    assert extract_json('{"a": 1}') == ({"a": 1}, "ok")
    assert extract_json('```json\n{"a": [1, 2]}\n```')[0] == {"a": [1, 2]}
    obj, st = extract_json('{"a": [1, 2,], }')
    assert obj == {"a": [1, 2]} and st == "repaired"
    obj, st = extract_json('{"facts": ["x", "y"], "actions": ["z", "незаверш')
    assert st == "repaired_truncated" and obj["facts"] == ["x", "y"]
    assert extract_json("немає json")[1] == "failed"
