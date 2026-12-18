# -*- coding: utf-8 -*-
"""Стан аналітичного сценарію сеансу (версія 1.1) без залежності від Streamlit.

Вкладки "Результативність", "Економіка" і "Рішення" не передають одна одній обчислених результатів. Зберігаються
лише вхідні припущення (словник store = частина st.session_state), а кожна вкладка обчислює результати заново тими
самими функціями kg.methodology.scenarios. Так NPV, індекс і погіршення завжди належать одному названому сценарію,
а зміна припущення поширюється на всі вкладки. Округлення застосовується лише до показу, ніколи до рішення.
"""
from __future__ import annotations

import math

from .methodology import scenarios as S

PREFIX = "kgan_"
PILOT_ENTERPRISE = "B"          # пілот і правила рішення розділу 3 описано для умовного підприємства Б

ECON_SCEN_FIELDS = ("rho", "alpha", "ds", "cost_mult")
ECON_ARCH_FIELDS = ("w", "platform", "setup", "coord_fte")
ECON_LABELS = {"rho": "коефіцієнт реалізації вивільненого часу", "alpha": "частка внутрішнього часу, оплачувана додатково",
               "ds": "скорочення часу пошуку, хв на зміну", "cost_mult": "множник витрат", "w": "оплата години, грн",
               "platform": "платформа на рік, грн", "setup": "налаштування в році 0, грн",
               "coord_fte": "координатор знань, частка ставки"}
EFF_COLS = ("група", "показник", "базове", "фактичне", "цільове", "напрям")
EFF_KEY = PREFIX + "eff_rows"
ECON_SEL_A = PREFIX + "econ_a"
ECON_SEL_SC = PREFIX + "econ_sc"


def finite(x) -> bool:
    return x is not None and not isinstance(x, bool) and isinstance(x, (int, float)) and math.isfinite(x)


# ------------------------------------------------------------------ економіка
def econ_key(a, sc, field):
    return f"{PREFIX}econ_{a}_{sc}_{field}"


def econ_defaults(a, sc) -> dict:
    """Вихідні припущення дисертації для умовного підприємства a і сценарію sc."""
    s0 = {k: (v[a] if isinstance(v, dict) else v) for k, v in S.SCEN[sc].items()}
    d = {k: float(s0[k]) for k in ECON_SCEN_FIELDS}
    d.update({k: float(S.ARCH[a][k]) for k in ECON_ARCH_FIELDS})
    return d


def econ_inputs(store, a, sc) -> tuple[dict, dict]:
    """(поточні припущення сеансу, вихідні припущення) для пари (a, sc). Кожна пара має власні припущення,
    тож перемикання підприємства чи сценарію ніколи не змішує значень різних сценаріїв."""
    d = econ_defaults(a, sc)
    return {f: store.get(econ_key(a, sc, f), d[f]) for f in d}, d


def econ_calc(a, sc, cur) -> dict:
    over = {k: cur[k] for k in ECON_SCEN_FIELDS}
    arch = S.copy_arch()
    arch[a].update({k: cur[k] for k in ECON_ARCH_FIELDS})
    return {"result": S.econ(a, sc, over, arch=arch), "over": over, "arch": arch}


def changes(cur, ref, labels=ECON_LABELS) -> list[tuple[str, float, float]]:
    return [(labels.get(k, k), ref[k], cur[k]) for k in ref if cur[k] != ref[k]]


def econ_selection(store) -> tuple[str, str]:
    a = store.get(ECON_SEL_A, PILOT_ENTERPRISE)
    sc = store.get(ECON_SEL_SC, S.BASE)
    return (a if a in S.ARCH else PILOT_ENTERPRISE), (sc if sc in S.SC else S.BASE)


# ------------------------------------------------------------------ результативність
def eff_reference_rows() -> list[dict]:
    return [{"група": g, "показник": n, "базове": b, "фактичне": a, "цільове": t,
             "напрям": "зменшення" if d < 0 else "зростання"} for g, items in S.EFF.items() for n, b, a, t, d in items]


def _num(v):
    if v is None:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError("значення показника має бути числом")
    if math.isnan(v):
        return None
    if not math.isfinite(v):
        raise ValueError("значення показника має бути скінченним числом")
    return v


def eff_rows(store) -> list[dict]:
    return store.get(EFF_KEY) or eff_reference_rows()


def eff_from_rows(rows) -> dict:
    eff = {}
    for r in rows:
        v = [_num(r[c]) for c in ("базове", "фактичне", "цільове")]
        eff.setdefault(r["група"], []).append((r["показник"], *v, -1 if r["напрям"] == "зменшення" else 1))
    return eff


def eff_changes(rows) -> list[str]:
    ref = {(r["група"], r["показник"]): r for r in eff_reference_rows()}
    out = []
    for r in rows:
        o = ref.get((r["група"], r["показник"]))
        for c in ("базове", "фактичне", "цільове"):
            if o is None or _same(o[c], r[c]) is False:
                out.append(f'{r["показник"]}: {c}')
    return out


def _same(a, b):
    a, b = _num(a), _num(b)
    return a == b


def eff_calc(rows) -> dict:
    return S.effectiveness(eff_from_rows(rows))


# ------------------------------------------------------------------ рішення
GATES = {"виконано": True, "не виконано": False, "невідомо": None}


def decision_inputs(store, gates_ok, manual=None) -> dict:
    """Входи і крок табл. 3.25 для поточного сценарію сеансу. manual - ручне коригування (явно позначається)."""
    a_sel, sc = econ_selection(store)
    cur, ref = econ_inputs(store, PILOT_ENTERPRISE, sc)
    e = econ_calc(PILOT_ENTERPRISE, sc, cur)["result"]
    rows = eff_rows(store)
    eff_error = None
    try:
        ef = eff_calc(rows)
        irt_point, bounds, dets = ef["irt"], ef["irt_bounds"], ef["deteriorations"]
    except ValueError as ex:
        ef, irt_point, bounds, dets, eff_error = None, None, None, [], str(ex)
    irt_dec = S.irt_for_decision(irt_point, bounds)
    vals = {"npv_fin": e["npv_fin"], "npv_eco": e["npv_eco"], "irt": irt_dec, "deteriorations": bool(dets)}
    if manual is not None:
        vals = {"npv_fin": manual["npv_fin"], "npv_eco": manual["npv_eco"], "irt": manual["irt"],
                "deteriorations": bool(manual["deteriorations"])}
    try:
        step, why = S.decide_checked(gates_ok, vals["npv_fin"], vals["npv_eco"], vals["irt"], vals["deteriorations"])
    except ValueError as ex:
        step, why = 2, f"некоректне значення: {ex}"
    return {"step": step, "why": why, "values": vals, "manual": manual is not None, "enterprise": PILOT_ENTERPRISE,
            "scenario": sc, "econ_selection_enterprise": a_sel, "econ_changes": changes(cur, ref),
            "eff_changes": eff_changes(rows) if eff_error is None else [], "eff_error": eff_error,
            "irt_point": irt_point, "irt_bounds": bounds, "irt_lower_level_rule": irt_dec is not None and irt_dec != irt_point,
            "deterioration_list": dets, "computed": {"npv_fin": e["npv_fin"], "npv_eco": e["npv_eco"], "irt": irt_dec,
                                                     "deteriorations": bool(dets)}}


def reset(store, prefix=""):
    """Видаляє збережені значення з префіксом (після чого діють вихідні припущення дисертації)."""
    for k in [k for k in store if k.startswith(PREFIX + prefix)]:
        del store[k]
