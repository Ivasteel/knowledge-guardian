from kg import conventional
from kg.retrieval import BM25Index, doc_matches_filters, fts_query, rrf
from kg.roles import can_view_approved
from kg.safety import find_commands, mark_commands

DOCS = [
    {"id": "A", "fields": {"title": "Redis у docker-compose", "body": "API не бачить redis після зміни мереж"},
     "meta": {"department": "Платформа", "technology": ["Docker", "Redis"]}},
    {"id": "B", "fields": {"title": "Міграції Flyway", "body": "дві міграції з однаковою версією після мерджу"},
     "meta": {"department": "Розробка", "technology": ["Flyway"]}},
]


def test_fts_query_prefix():
    q = fts_query("Міграції після мерджу", 5)
    assert '"мігра"*' in q and " OR " in q


def test_bm25_and_filters():
    idx = BM25Index(DOCS, ["title", "body"], [2.0, 1.0], prefix_len=5)
    assert idx.search("міграція flyway")[0][0] == "B"
    assert idx.search("мережі redis", filters={"department": "Розробка"}) == []
    assert doc_matches_filters(DOCS[0]["meta"], {"technology": "docker"})


def test_rrf():
    fused = rrf([[("A", 1), ("B", 0.5)], [("B", 0.9), ("A", 0.1)]], k=60)
    assert {d for d, _ in fused} == {"A", "B"}


def test_commands_never_executed():
    txt = "1. Виконайте `docker network inspect backend`.\ngit rebase main\nSELECT * FROM orders;"
    cmds = find_commands(txt)
    assert any("docker network inspect" in c for c in cmds)
    assert any(c.startswith("git rebase") for c in cmds)
    assert any(c.upper().startswith("SELECT") for c in cmds)
    mk = mark_commands(txt)
    assert mk["executed"] is False and mk["warning"]


def test_access_matrix():
    rec = {"access_level": "restricted", "department": "D1", "author_id": "u1"}
    emp_same = {"user_id": "u2", "role": "employee", "department": "D1", "active": 1}
    rev_same = {"user_id": "r1", "role": "reviewer", "department": "D1", "active": 1}
    author = {"user_id": "u1", "role": "employee", "department": "D1", "active": 1}
    other = {"user_id": "u3", "role": "employee", "department": "D2", "active": 1}
    assert not can_view_approved(emp_same, rec) and can_view_approved(rev_same, rec) and can_view_approved(author, rec)
    assert not can_view_approved(other, {**rec, "access_level": "department"})
    assert can_view_approved(other, {**rec, "access_level": "public"})
    assert not can_view_approved({**author, "active": 0}, {**rec, "access_level": "public"})


def test_rule_extract_schema():
    out = conventional.rule_extract("Вчора впав сервіс. Мабуть, через пам'ять. Я перезапустив його. Після цього все запрацювало. "
                                    "Треба додати моніторинг.", "Збій сервісу")
    assert out["causes"] and out["causes"][0]["certainty"] == "suspected"
    assert out["actions"] and out["outcomes"] and out["recommendations"]
    assert conventional.best_excerpt("перезапуск сервісу", "Перше речення. Я перезапустив сервіс. Інше.")
