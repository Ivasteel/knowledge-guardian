# -*- coding: utf-8 -*-
"""Версія 1.1: правила рішення табл. 3.25 з повною точністю, межі рівнів, відсутні і нескінченні входи,
узгодженість стану сценарію між вкладками аналітики (kg.analytics_state)."""
import math

import pytest

import kg_analytics_ui as AN
from kg import analytics_state as AS
from kg.methodology import scenarios as S

EPS = 1e-9
NAN, INF = float("nan"), float("inf")


# ---------------------------------------------------------------- кожне з десяти правил (табл. 3.25 дисертації)
@pytest.mark.parametrize("gates,nf,ne,irt,det,step", [
    (False, 1, 1, 0.9, False, 1),        # умови запуску не виконано
    (None, 1, 1, 0.9, False, 1),         # стан невідомий = невиконання
    (True, None, 1, 0.9, False, 2),      # NPV не визначено
    (True, 1, 1, None, False, 2),        # індекс не визначено
    (True, -1, -1, 0.9, False, 3),       # обидві від’ємні
    (True, -1, 0, 0.9, False, 4),        # фінансова від’ємна, економічна невід’ємна
    (True, 0, -1, 0.9, False, 5),        # фінансова невід’ємна, економічна від’ємна
    (True, 0, 0, 0.9, True, 6),          # (50; 100], є погіршення
    (True, 0, 0, 0.9, False, 7),         # (75; 100], погіршень немає
    (True, 0, 0, 0.6, False, 8),         # (50; 75]
    (True, 0, 0, 0.4, True, 9),          # (25; 50] (погіршення не змінюють кроку на цьому рівні)
    (True, 0, 0, 0.1, False, 10),        # [0; 25]
])
def test_each_rule(gates, nf, ne, irt, det, step):
    assert S.decide_checked(gates, nf, ne, irt, det)[0] == step


@pytest.mark.parametrize("x", [-1e-12, -0.004, -0.04, -0.049999, -1.0, -5766.99])
def test_negative_npv_near_zero_stays_negative(x):
    # значення, які при показі в тис. грн з одним знаком виглядають як "-0,0" чи "0,0", лишаються від’ємними
    assert S.decide_checked(True, x, 1.0, 0.6, False)[0] == 4
    assert S.decide_checked(True, 1.0, x, 0.6, False)[0] == 5
    assert S.decide_checked(True, x, x, 0.6, False)[0] == 3


def test_zero_npv_is_non_negative_and_positive_side():
    assert S.decide_checked(True, 0.0, 0.0, 0.6, False)[0] == 8
    assert S.decide_checked(True, -0.0, -0.0, 0.6, False)[0] == 8      # -0.0 не менше за нуль
    assert S.decide_checked(True, 1e-12, 1e-12, 0.6, False)[0] == 8


@pytest.mark.parametrize("b,below,at,above", [(0.25, 10, 10, 9), (0.50, 9, 9, 8), (0.75, 8, 8, 7)])
def test_effectiveness_level_boundaries(b, below, at, above):
    assert S.decide_checked(True, 1, 1, b - EPS, False)[0] == below
    assert S.decide_checked(True, 1, 1, b, False)[0] == at               # межа включена до нижчого рівня
    assert S.decide_checked(True, 1, 1, b + EPS, False)[0] == above


def test_deterioration_boundary_at_fifty_percent():
    assert S.decide_checked(True, 1, 1, 0.5, True)[0] == 9
    assert S.decide_checked(True, 1, 1, 0.5 + EPS, True)[0] == 6
    assert S.decide_checked(True, 1, 1, 0.0, False)[0] == 10
    assert S.decide_checked(True, 1, 1, 1.0, False)[0] == 7


@pytest.mark.parametrize("bad", [NAN, INF, -INF, None, "1", True])
def test_missing_and_non_finite_inputs_are_undefined(bad):
    assert S.decide_checked(True, bad, 1, 0.6, False)[0] == 2
    assert S.decide_checked(True, 1, bad, 0.6, False)[0] == 2
    assert S.decide_checked(True, 1, 1, bad, False)[0] == 2
    assert S.decide_checked(False, bad, bad, bad, False)[0] == 1     # умови запуску перевіряються першими


def test_irt_out_of_range_rejected():
    with pytest.raises(ValueError):
        S.decide_checked(True, 1, 1, 1.2, False)
    with pytest.raises(ValueError):
        S.decide_checked(True, 1, 1, -0.1, False)


def test_decide_checked_agrees_with_reference_decide_on_grid():
    for nf in (-1.0, -1e-9, 0.0, 1e-9, 1.0):
        for ne in (-1.0, -1e-9, 0.0, 1e-9, 1.0):
            for i in range(0, 1001, 7):
                for det in (True, False):
                    assert S.decide_checked(True, nf, ne, i / 1000, det)[0] == S.decide(True, True, nf, ne, i / 1000, det)


def test_lower_level_rule_for_bounds_in_different_levels():
    # межі (0,45; 0,55) у різних рівнях: застосовується нижня межа
    assert S.irt_for_decision(0.52, (0.45, 0.55)) == 0.45
    assert S.irt_for_decision(0.60, (0.55, 0.70)) == 0.60        # один рівень - точкове значення
    assert S.irt_for_decision(None, (0.4, 0.6)) is None
    assert S.irt_for_decision(NAN, None) is None
    e = S.effectiveness()
    assert S.irt_for_decision(e["irt"], e["irt_bounds"]) == e["irt"]     # пілот Б: межі в одному рівні


# ---------------------------------------------------------------- показ не впливає на рішення
@pytest.mark.parametrize("x", [-40.0, -49.99, -0.01, 40.0])
def test_display_precision_cannot_change_decision(x):
    shown = AN.k1(x)                                    # "-0,0" або "0,0" тис. грн
    assert shown in ("-0,0", "0,0")
    assert shown.startswith("-") == (x < 0)             # знак показується
    st = {}
    # рішення бере неокруглене значення
    manual = {"npv_fin": x, "npv_eco": 1000.0, "irt": 0.6, "deteriorations": False}
    r = AS.decision_inputs(st, True, manual)
    assert r["step"] == (4 if x < 0 else 8) and r["manual"]


def test_display_helpers_handle_missing_and_non_finite():
    for v in (None, NAN, INF):
        assert AN.num(v) == "-" and AN.pc(v) == "-" and AN.k1(v) == "-"
    assert AN.num(-0.04) == "-0,0" and AN.pc(0.0035) == "0,4"


# ---------------------------------------------------------------- стан сценарію між вкладками
def test_reference_session_reproduces_dissertation_decision():
    r = AS.decision_inputs({}, True)
    e = S.econ("B", S.BASE)
    assert r["values"]["npv_fin"] == e["npv_fin"] and r["values"]["npv_eco"] == e["npv_eco"]   # без округлення
    assert r["step"] == 4 and not r["econ_changes"] and not r["eff_changes"] and not r["manual"]


def test_econ_change_propagates_to_decision():
    st = {AS.econ_key("B", S.BASE, "rho"): 0.6}
    r = AS.decision_inputs(st, True)
    assert r["values"]["npv_fin"] > 0 and r["step"] == 6         # фінансова NPV стала додатною, погіршення лишились
    assert r["econ_changes"] and r["econ_changes"][0][0].startswith("коефіцієнт реалізації")
    over = {"rho": 0.6, "alpha": 0.5, "ds": 5.0, "cost_mult": 1.0}
    assert r["values"]["npv_fin"] == S.econ("B", S.BASE, over)["npv_fin"]


def test_scenarios_and_enterprises_do_not_mix():
    st = {AS.econ_key("B", S.BASE, "rho"): 0.9, AS.ECON_SEL_SC: "песимістичний"}
    r = AS.decision_inputs(st, True)
    # обрано песимістичний сценарій: зміна базового сценарію на нього не впливає
    assert r["scenario"] == "песимістичний" and not r["econ_changes"]
    assert r["values"]["npv_fin"] == S.econ("B", "песимістичний")["npv_fin"]
    st2 = {AS.ECON_SEL_A: "A", AS.econ_key("A", S.BASE, "rho"): 0.9}
    r2 = AS.decision_inputs(st2, True)
    # в економіці обрано А: рішення пілоту все одно для Б, припущення А не підмішуються
    assert r2["enterprise"] == "B" and r2["econ_selection_enterprise"] == "A"
    assert r2["values"]["npv_fin"] == S.econ("B", S.BASE)["npv_fin"]


def test_effectiveness_change_propagates_and_reset_restores():
    rows = AS.eff_reference_rows()
    for r in rows:
        if r["показник"].startswith("Повторювані помилки"):
            r["фактичне"] = 4.0
        if r["показник"].startswith("Фактичні витрати"):
            r["фактичне"] = 100.0
    st = {AS.EFF_KEY: rows, AS.econ_key("B", S.BASE, "rho"): 0.6}
    r = AS.decision_inputs(st, True)
    assert not r["values"]["deteriorations"] and r["eff_changes"] and r["step"] == 8
    AS.reset(st, "")
    r0 = AS.decision_inputs(st, True)
    assert r0["step"] == 4 and not r0["eff_changes"] and not r0["econ_changes"] and st == {}


def test_missing_effectiveness_data_gives_undefined():
    rows = AS.eff_reference_rows()
    for r in rows:
        if r["група"] == "кадрові":
            r["фактичне"] = float("nan")
    r = AS.decision_inputs({AS.EFF_KEY: rows}, True)
    assert r["values"]["irt"] is None and r["step"] == 2


def test_invalid_effectiveness_data_reported_not_raised():
    rows = AS.eff_reference_rows()
    rows[1]["фактичне"] = "abc"                          # нечислове значення
    r = AS.decision_inputs({AS.EFF_KEY: rows}, True)
    assert r["step"] == 2 and r["eff_error"] and r["values"]["irt"] is None
    rows[1]["фактичне"] = float("inf")                   # нескінченне значення
    r = AS.decision_inputs({AS.EFF_KEY: rows}, True)
    assert r["step"] == 2 and r["eff_error"]


def test_switching_values_and_tornado_use_stated_reference():
    assert S.switching_values("B") == S.switching_values("B", sc=S.BASE)
    t0 = {r["param"]: r for r in S.tornado("B")}
    t1 = {r["param"]: r for r in S.tornado("B", over={"alpha": 0.5})}   # те саме, що й вихідне значення
    assert all(math.isclose(t0[k]["npv_lo"], t1[k]["npv_lo"]) for k in t0)
    t2 = {r["param"]: r for r in S.tornado("B", over={"ds": 10.0})}
    k = "Коефіцієнт реалізації вивільненого часу"
    assert t2[k]["npv_lo"] > t0[k]["npv_lo"]              # точка відліку справді змінилася
