# -*- coding: utf-8 -*-
"""Регресійні тести модуля методики (версія 1.1) проти реєстрів чисел дисертації і статей 2-3.

Очікувані значення взято з реєстрів NUMBERS_REGISTER_A1_A2 (ідентифікатори A2-...) і NUMBERS_REGISTER_A3 (A3-...)
та з таблиць статей (заокруглення до одного знака, як у текстах). Тести не змінюють наукових результатів:
вони лише підтверджують, що калькулятор відтворює зафіксовані значення.
"""
import hashlib
from pathlib import Path

import pytest

from kg import methodology as M
from kg.methodology import scenarios as S


def r1(x):
    return round(x * 100 + 1e-9, 1) if x is not None else None


def k1(x):
    return round(x / 1000, 1)


def test_vendored_models_are_byte_identical():
    p = Path(M.__file__).parent / "kg_models.py"
    assert hashlib.sha256(p.read_bytes()).hexdigest() == M.KG_MODELS_SHA256


# ---------------------------------------------------------------- пріоритетність процесів (A2-1А1..A2-1Б6)
@pytest.mark.parametrize("arch,expected", [
    ("A", {"А1": (80.0, 56.3, "першочерговий"), "А2": (85.0, 56.3, "першочерговий"),
           "А3": (70.0, 56.3, "обов’язковий захист"), "А4": (65.0, 62.5, "першочерговий"),
           "А5": (60.0, 37.5, "підготовчий"), "А6": (45.0, 62.5, "поточний")}),
    ("B", {"Б1": (90.0, 62.5, "першочерговий"), "Б2": (80.0, 50.0, "обов’язковий захист"),
           "Б3": (70.0, 81.3, "першочерговий"), "Б4": (70.0, 50.0, "першочерговий"),
           "Б5": (80.0, 56.3, "першочерговий"), "Б6": (35.0, 81.3, "поточний")}),
])
def test_process_priorities(arch, expected):
    rows = {r["process"].split()[0]: r for r in S.process_priorities(S.PROCESSES[arch])}
    for code, (need, feas, quad) in expected.items():
        assert (r1(rows[code]["need"]), r1(rows[code]["feas"]), rows[code]["quadrant"]) == (need, feas, quad)


def test_process_robustness_B4_and_B5():
    rows = {r["process"].split()[0]: r for r in S.process_priorities(S.PROCESSES["B"], robustness_n=5000)}
    assert r1(rows["Б4"]["robust"]) == 50.6      # A2-1Б4
    assert r1(rows["Б5"]["robust"]) == 97.7      # A2-1Б5


# ---------------------------------------------------------------- критичність знань (A2-31..A2-36)
def test_knowledge_criticality_table():
    rows = S.knowledge_table()
    exp = [  # V, e0, e1, R0 нез., R0 верх., R1 нез., R1 верх., ІКЗ0, ІКЗ1
        (83.3, 3.0, 63.0, 4.9, 19.4, 1.9, 7.4, 4.0, 1.5),
        (91.7, 0.0, 54.0, 25.0, 25.0, 11.5, 11.5, 22.9, 10.5),
        (83.3, 15.0, 72.0, 1.3, 17.0, 0.4, 5.6, 1.1, 0.4),
        (50.0, 30.0, 85.5, 2.1, 10.5, 0.4, 2.2, 1.1, 0.2),
        (83.3, 8.0, 54.0, 27.6, 27.6, 13.8, 13.8, 23.0, 11.5),
        (66.7, 10.0, 45.0, 90.0, 90.0, 55.0, 55.0, 60.0, 36.7),
    ]
    for row, e in zip(rows, exp):
        got = (r1(row["V"]), r1(row["e0"]), r1(row["e1"]), r1(row["R0"]["independent"]), r1(row["R0"]["frechet_high"]),
               r1(row["R1"]["independent"]), r1(row["R1"]["frechet_high"]), r1(row["IKZ0"]), r1(row["IKZ1"]))
        assert got == e, row["object"]
    assert rows[5]["deficit"] and rows[5]["n"] == 0


def test_frechet_and_common_event():
    rows = S.knowledge_table()
    p = S.loss_probability(rows[0]["qs"], S.COMMON)          # A2-41
    assert (r1(p["independent"]), r1(p["frechet_low"]), r1(p["frechet_high"]), r1(p["common_event"])) == (5.0, 0.0, 20.0, 8.2)
    p3 = S.loss_probability(rows[2]["qs"], S.COMMON)         # A2-43
    assert (r1(p3["independent"]), r1(p3["frechet_high"]), r1(p3["common_event"])) == (1.5, 20.0, 5.8)
    with pytest.raises(ValueError):
        S.loss_probability([], 0.0)                          # наявний дефіцит: імовірність не обчислюють


# ---------------------------------------------------------------- портфель (A2-61..A2-63)
def test_portfolio_effects_and_budgets():
    eff = S.portfolio_effects(S.knowledge_table())
    assert [round(eff[k] * 100, 1) for k in sorted(eff)] == [10.0, 12.4, 9.5, 4.2, 11.5]
    assert 6 not in eff                                      # знання без носія - відновлення, не портфель
    assert S.best_portfolio(16) is None
    got = {b: round(S.best_portfolio(b)["effect"] * 100, 1) for b in (20, 32, 40, 56, 68)}
    assert got == {20: 9.5, 32: 21.0, 40: 25.2, 56: 37.5, 68: 47.5}
    assert S.best_portfolio(40)["selected"] == [3, 4, 5]
    assert S.best_portfolio(68)["selected"] == [1, 2, 3, 4, 5]


# ---------------------------------------------------------------- результативність (A3-007..A3-039)
def test_effectiveness_index():
    e = S.effectiveness()
    g = e["groups"]
    assert [r1(g[k]) for k in ("знаннєві", "кадрові", "процесні", "економічні")] == [66.1, 83.3, 55.0, 31.3]
    assert r1(e["irt"]) == 58.9 and e["level"] == "суттєвий результат"
    assert (r1(e["irt_bounds"][0]), r1(e["irt_bounds"][1])) == (53.4, 61.7)
    assert (r1(e["group_bounds"]["знаннєві"][0]), r1(e["group_bounds"]["знаннєві"][1])) == (44.1, 77.4)
    assert len(e["deteriorations"]) == 2                     # повторювані помилки і перевищення бюджету
    usage = next(r for r in e["rows"] if r["indicator"].startswith("Частка працівників"))
    assert r1(usage["z"]) == 120.0 and usage["r"] == 1.0     # A3-017, A3-018


# ---------------------------------------------------------------- економіка (стаття 3, табл. 4; A3 реєстр)
@pytest.mark.parametrize("arch,sc,fin,eco", [
    ("A", "песимістичний", -902.7, -798.4), ("A", "базовий умовний", -196.3, -87.7), ("A", "оптимістичний", 342.2, 458.5),
    ("B", "песимістичний", -1903.1, -1554.5), ("B", "базовий умовний", -5.8, 454.4), ("B", "оптимістичний", 1610.1, 2119.1),
])
def test_npv_signs_and_values(arch, sc, fin, eco):
    e = S.econ(arch, sc)
    assert (k1(e["npv_fin"]), k1(e["npv_eco"])) == (fin, eco)


def test_variants_and_regret():
    exp = {"A": {"1": (-442.7, -61.0, 244.0, 13.1, 442.7), "2": (-539.3, -108.0, 224.4, -37.3, 539.3),
                 "3": (-902.7, -196.3, 342.2, -87.7, 902.7), "0": (0.0, 0.0, 0.0, 0.0, 342.2)},
           "B": {"1": (-926.4, 105.9, 1023.2, 399.0, 926.4), "2": (-1135.0, 25.0, 1023.3, 318.8, 1135.0),
                 "3": (-1903.1, -5.8, 1610.1, 454.4, 1903.1), "0": (0.0, 0.0, 0.0, 0.0, 1610.1)}}
    for arch, rows in exp.items():
        v = S.variants(arch)
        for k, (p, b, o, eb, mr) in rows.items():
            n = v[k]["npv"]
            assert (k1(n["песимістичний"]["fin"]), k1(n["базовий умовний"]["fin"]), k1(n["оптимістичний"]["fin"]),
                    k1(n["базовий умовний"]["eco"]), k1(v[k]["max_regret"])) == (p, b, o, eb, mr), (arch, k)


def test_switching_values_and_tornado():
    sb, sa = S.switching_values("B"), S.switching_values("A")
    assert (r1(sb["rho"]), round(sb["ds"], 1)) == (40.3, 5.1)
    assert (r1(sa["rho"]), round(sa["ds"], 1)) == (76.1, 11.9)
    t = {r["param"]: r for r in S.tornado("B")}
    a = t["Частка внутрішнього часу, оплачувана додатково"]
    rho = t["Коефіцієнт реалізації вивільненого часу"]
    assert (round(a["npv_lo"] / 1000), round(a["npv_hi"] / 1000)) == (-532, 205)
    assert (round(rho["npv_lo"] / 1000), round(rho["npv_hi"] / 1000)) == (-360, 348)


# ---------------------------------------------------------------- порогова умова ШІ (стаття 3, формула (6))
def test_ai_threshold():
    X = S.AI_EXAMPLE
    base = S.ai_increment(X["Q"], X["t0"] - X["t1"], X["C"], X["rho"], X["I0"], X["O"], X["r"], X["T"])
    assert round(base["npv"], 2) == 8234.16 and base["H"] == 400 and round(base["B"]) == 48000
    dtm = S.dt_min(X["Q"], X["C"], X["rho"], X["I0"], X["O"], X["r"], X["T"])
    assert round(dtm, 6) == 4.773734
    assert round(S.dt_min(X["Q"], X["C"], X["rho"], X["I0"], X["O"], X["r"], X["T"], ramp=[.5, 1, 1, 1, 1]), 1) == 5.4
    assert round(S.dt_min(X["Q"], X["C"], X["rho"], X["I0"], X["O"], X["r"], X["T"], extra=15000), 1) == 6.3
    pos = sum(S.ai_increment(Q, dt, X["C"], rho, X["I0"], X["O"], X["r"], X["T"])["npv"] > 0
              for Q in (200, 400, 600, 800) for dt in (2, 4, 6, 8) for rho in (0.25, 0.40, 0.60))
    assert pos == 25


# ---------------------------------------------------------------- правила рішення (табл. 3.25)
def test_decision_rules_complete_and_ordered():
    hits = {}
    for g in (True, False):
        for dfn in (True, False):
            for nf in (-1.0, 0.0, 1.0):
                for ne in (-1.0, 0.0, 1.0):
                    for i in range(1001):
                        for det in (True, False):
                            k = S.decide(g, dfn, nf, ne, i / 1000, det)
                            hits[k] = hits.get(k, 0) + 1
    assert sum(hits.values()) == 72072 and sorted(hits) == list(range(1, 11))
    assert set(S.DECISION_RULES) == set(range(1, 11))
    # приклад пілоту з двома погіршеннями за невід’ємних NPV: крок 6 (умовно, стаття 3)
    assert S.decide(True, True, 1.0, 1.0, 0.589, True) == 6
    # з фінансовою NPV умовного підприємства Б (-5,8 тис. грн) спрацьовує крок 4
    e = S.econ("B", "базовий умовний")
    assert S.decide(True, True, e["npv_fin"], e["npv_eco"], 0.589, True) == 4


def test_calculator_overrides_do_not_change_reference():
    arch = S.copy_arch()
    arch["B"]["platform"] = 0
    changed = S.econ("B", "базовий умовний", arch=arch)["npv_fin"]
    assert changed > S.econ("B", "базовий умовний")["npv_fin"]
    assert S.ARCH["B"]["platform"] == 90000
