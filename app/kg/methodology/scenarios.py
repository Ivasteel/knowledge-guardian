# -*- coding: utf-8 -*-
"""Сценарні розрахунки розділу 3 дисертації для інтерактивного калькулятора (версія прототипу 1.1).

Джерела (формули і параметри перенесено без змін, перевіряє tests/unit/test_methodology_regression.py):
- run_ch3.py: PROCESSES, NEED_W, FEAS_W (пріоритетність процесів), KOBJ, COMMON (критичність знань),
  EFF (результативність), ARCH, SCEN, PHI, SHIFTS, FTE_H, K_OVH, M_EXP, RATE, T, econ(), граничні значення, торнадо;
- expand_ch3.py: ALT і alt_npv() (варіанти механізму), мінімакс втраченої можливості, години і ефект заходів портфеля;
- practical_validation_v4.py: ai_increment(), dt_min() (порогова умова доцільності функцій ШІ);
- табл. 3.25 дисертації (табл. 6 статті 3): decide() - впорядковані правила рішення.
Типи даних (Р-26): П - сценарне припущення, І - ілюстративне значення, РА - розрахунок автора за даними Держстату.
Жодне значення не є даними підприємства; калькулятор лише дозволяє змінити вхідні припущення.
"""
from __future__ import annotations

import copy
import itertools
import math

from .kg_models import (bisect_zero, check_rate, check_share, cumulative_discounted, discounted_payback,
                        group_bounds, group_index, ipp, ipp_weight_robustness, irt, irt_bounds, irt_level,
                        loss_probability, loss_risk, npv, payback_info, progress, quadrant, roi, significance)

ILLUSTRATIVE_NOTE = ("Сценарний розрахунок для умовного підприємства за припущеннями розділу 3 дисертації; "
                     "не дані реального підприємства.")

# ================================================================== пріоритетність процесів (run_ch3.py, розділ 2)
NEED_LABELS = {"N1": "значущість процесу", "N2": "залежність від неявного знання", "N3": "частота виконання",
               "N4": "наслідки помилки", "N5": "концентрація знання"}
FEAS_LABELS = {"F1": "формалізованість процесу", "F2": "цифрові засоби на робочому місці",
               "F3": "доступність носіїв і фахівця з перевірки", "F4": "прийнятність проєктів ШІ"}
NEED_W = {'N1': .2, 'N2': .2, 'N3': .2, 'N4': .2, 'N5': .2}     # П: рівні ваги до експертного розподілу 100 балів
FEAS_W = {'F1': .25, 'F2': .25, 'F3': .25, 'F4': .25}


def proc(need, feas, safety=False):
    return {'need': dict(zip(['N1', 'N2', 'N3', 'N4', 'N5'], need)),
            'feas': dict(zip(['F1', 'F2', 'F3', 'F4'], feas)), 'safety': safety}


PROCESSES = {
    'A': {'А1 Налагодження пакувальної лінії': proc((4, 5, 4, 3, 5), (3, 3, 3, 4)),
          'А2 Дотримання рецептури, перехід між партіями': proc((5, 4, 5, 5, 3), (4, 4, 3, 2)),
          'А3 Санітарна обробка обладнання': proc((4, 3, 5, 5, 2), (4, 3, 4, 2), True),
          'А4 Вхідний контроль сировини': proc((4, 3, 4, 4, 3), (4, 3, 4, 3)),
          'А5 Обслуговування холодильного обладнання': proc((3, 4, 2, 4, 4), (2, 2, 2, 4)),
          'А6 Планування виробництва': proc((3, 3, 3, 2, 3), (3, 4, 3, 4))},
    'B': {'Б1 Налагодження верстатів з ЧПК': proc((5, 5, 5, 4, 4), (3, 4, 3, 4)),
          'Б2 Зварювання відповідальних вузлів': proc((5, 4, 4, 5, 3), (4, 3, 3, 2), True),
          'Б3 Контроль геометрії деталей': proc((4, 3, 5, 4, 3), (5, 4, 4, 4)),
          'Б4 Планово-попереджувальний ремонт': proc((4, 4, 3, 4, 4), (3, 3, 2, 4)),
          'Б5 Підготовка керуючих програм': proc((4, 5, 3, 4, 5), (3, 4, 2, 4)),
          'Б6 Комплектація і внутрішня логістика': proc((2, 2, 4, 2, 2), (4, 4, 4, 5))},
}


def process_priorities(processes, need_w=None, feas_w=None, robustness_n=0):
    """Потреба в трансформації і здійсненність змін (формула (1) статті 2), група процесу, стійкість до ваг."""
    need_w = need_w or NEED_W
    feas_w = feas_w or FEAS_W
    rob = ipp_weight_robustness(processes, need_w, feas_w, n=robustness_n) if robustness_n else {}
    rows = []
    for name, v in processes.items():
        n_, f_ = ipp(v['need'], need_w), ipp(v['feas'], feas_w)
        rows.append({'process': name, 'need': n_, 'feas': f_, 'safety': v['safety'],
                     'quadrant': quadrant(n_, f_, v['safety']), 'quadrant_without_safety': quadrant(n_, f_, False),
                     'robust': rob.get(name)})
    return rows


# ================================================================== критичність знань (run_ch3.py, умовне підприємство Б)
COMMON = 0.05   # П: імовірність спільної події (одночасне вибуття всіх носіїв)
KOBJ = [
    # назва, (наслідки, час відновлення, неявність), q носіїв, c до, a до, c після, a після, безпека, L_k грн (П)
    ('З1 Режими різання для нових марок сталі', (4, 4, 5), [0.25, 0.20], .10, .30, .70, .90, False, 60000),
    ('З2 Діагностика несправностей гідравліки преса', (5, 5, 4), [0.25], .00, .20, .60, .90, False, 150000),
    ('З3 Технологія зварювання відповідальних вузлів', (5, 4, 4), [0.20, 0.25, 0.30], .30, .50, .80, .90, True, 120000),
    ('З4 Вимірювання геометрії на координатно-вимірювальній машині', (4, 3, 2), [0.15, 0.20], .50, .60, .90, .95, False, 30000),
    ('З5 Керуючі програми для складних деталей', (4, 5, 4), [0.30], .20, .40, .60, .90, False, 80000),
    ('З6 Налагодження застарілого верстата (носій уже вибув)', (3, 4, 4), [], .20, .50, .50, .90, False, 40000),
]


def knowledge_row(name, scores, qs, c0, a0, c1, a1, safety=False, common=COMMON):
    """Вагомість V, ризик утрати R = (1 - c·a)·P і індекс критичності ІКЗ = V·R до і після заходів (формули (2)-(4) статті 2)."""
    V = significance(*scores)
    r0 = loss_risk(qs, c0, a0, common)
    r1 = loss_risk(qs, c1, a1, common)
    keys = ('independent', 'frechet_low', 'frechet_high', 'common_event')
    return {'object': name, 'V': V, 'n': len(qs), 'qs': list(qs), 'safety': safety, 'e0': r0['e'], 'e1': r1['e'],
            'deficit': r0['deficit'], 'R0': {k: r0[k] for k in keys}, 'R1': {k: r1[k] for k in keys},
            'IKZ0': V * r0['independent'], 'IKZ0_hi': V * r0['frechet_high'],
            'IKZ1': V * r1['independent'], 'IKZ1_hi': V * r1['frechet_high']}


def knowledge_table(objects=None, common=COMMON):
    return [knowledge_row(n, s, q, c0, a0, c1, a1, saf, common) for n, s, q, c0, a0, c1, a1, saf, _ in (objects or KOBJ)]


# ================================================================== портфель заходів (expand_ch3.py)
PORTFOLIO_HOURS = {1: 12, 2: 16, 3: 20, 4: 8, 5: 12}   # П: потрібний час заходу щодо знання З1-З5, год
PORTFOLIO_MANDATORY = {3}                                 # З3 пов'язане з безпекою: захід обов'язковий


def portfolio_effects(rows):
    """Ефект заходу v_k = V·(e1 - e0)·min q: зниження ІКЗ за верхньою межею ймовірності; знання без носія (n = 0)
    до портфеля не входить - для нього потрібне відновлення компетенції, а не збереження."""
    return {j: k['V'] * (k['e1'] - k['e0']) * min(k['qs']) for j, k in enumerate(rows, 1) if k['qs']}


def best_portfolio(budget, hours=None, effects=None, mandatory=None):
    """Повний перебір наборів заходів (формула (5) статті 2). None, якщо обов'язкові заходи не вміщуються у фонд."""
    hours = PORTFOLIO_HOURS if hours is None else hours      # порожній набір заходів - не еталонний приклад
    mandatory = PORTFOLIO_MANDATORY if mandatory is None else set(mandatory)
    effects = effects if effects is not None else portfolio_effects(knowledge_table())
    feasible = []
    for n in range(len(hours) + 1):
        for ids in itertools.combinations(sorted(hours), n):
            used = sum(hours[x] for x in ids)
            if mandatory <= set(ids) and used <= budget:
                feasible.append((sum(effects[x] for x in ids), -used, ids))
    if not feasible:
        return None
    score, neg, ids = max(feasible)
    return {'budget': budget, 'selected': list(ids), 'hours': -neg, 'effect': score}


# ================================================================== результативність (run_ch3.py, пілот умовного підприємства Б)
EFF = {
    'знаннєві': [('Частка критичних знань у верифікованих процедурах, %', 15, 52, 60, +1),
                 ('Частка критичних знань з одним носієм, %', 40, 30, 20, -1),
                 ('Частка успішних пошуків у базі знань, %', None, 78, 80, +1)],
    'кадрові': [('Час до самостійної роботи нового працівника, робочих днів', 20, 16, 15, -1),
                ('Години наставника на одного нового працівника', 40, 33, 30, -1),
                ('Частка працівників, які щотижня користуються процедурами, %', 0, 72, 60, +1)],
    'процесні': [('Повторювані помилки, випадків на місяць', 6, 7, 4, -1),
                 ('Середній час усунення типової несправності, хв', 90, 75, 70, -1),
                 ('Покриття критичних операцій процедурами, %', 20, 65, 70, +1)],
    'економічні': [('Частка вивільненого часу, реалізована у грошовому ефекті, %', 0, 25, 40, +1),
                   ('Фактичні витрати пілоту, % від бюджету', 100, 104, 100, -1)],
}


def effectiveness(eff=None):
    """Ступені досягнення (формула (1) статті 3), індекси груп, ІРТ (2), межі за неповних даних (3), рівень і погіршення."""
    eff = eff or EFF
    rows, gidx, grouped = [], {}, {}
    for g, items in eff.items():
        rr = []
        for name, b, a, t, d in items:
            p = progress(b, a, t, d)
            rr.append(p)
            row = {'group': g, 'indicator': name, 'b': b, 'a': a, 't': t, 'dir': d, **p}
            rows.append(row)
            grouped.setdefault(g, []).append(row)
        gidx[g] = group_index(rr)
    gb, ib = irt_bounds(grouped)
    val = irt(gidx)
    return {'rows': rows, 'groups': gidx, 'group_bounds': gb, 'irt': val, 'irt_bounds': ib, 'level': irt_level(val),
            'deteriorations': [r['indicator'] for r in rows if r['status'] == 'погіршення']}


# ================================================================== економіка (run_ch3.py)
SHIFTS = 240            # П: змін на рік на одного працівника
FTE_H = 1976            # П: річний фонд робочого часу, год
K_OVH = 1.22            # П: коефіцієнт витрат на оплату праці з нарахуваннями
M_EXP = 1.3             # П: коефіцієнт оплати досвідчених працівників (наставники, носії знань)
RATE = 0.10             # П: реальна ставка дисконтування (постійні ціни 2025 р.)
T = 5                   # П: горизонт, років
ARCH = {
    'A': {'name': 'А: харчове підприємство (C10–C12), 50 працівників', 'L': 50, 'h': 0.332, 'w': 175.31,
          's_cov': 0.6, 'L_cov': 25, 'E0': 12, 'err_cost': 12000, 'holders': 6,
          'setup': 80000, 'devices': 30000, 'platform': 60000, 'coord_fte': 0.10},
    'B': {'name': 'Б: металообробне підприємство (C24_C25), 150 працівників', 'L': 150, 'h': 0.262, 'w': 207.24,
          's_cov': 0.5, 'L_cov': 70, 'E0': 20, 'err_cost': 20000, 'holders': 12,
          'setup': 120000, 'devices': 60000, 'platform': 90000, 'coord_fte': 0.25},
}
SCEN = {  # П
    'песимістичний': {'dD': {'A': 2, 'B': 3}, 'dHm': {'A': 4, 'B': 6}, 'ds': 2, 'err_red': .10, 'rho': .2,
                      'ramp': [.3, .7, .7], 'cost_mult': 1.2, 'hold_h': 3.0, 'alpha': 1.0},
    'базовий умовний': {'dD': {'A': 4, 'B': 5}, 'dHm': {'A': 8, 'B': 12}, 'ds': 5, 'err_red': .25, 'rho': .4,
                        'ramp': [.5, 1, 1], 'cost_mult': 1.0, 'hold_h': 2.0, 'alpha': 0.5},
    'оптимістичний': {'dD': {'A': 6, 'B': 8}, 'dHm': {'A': 12, 'B': 18}, 'ds': 8, 'err_red': .40, 'rho': .6,
                      'ramp': [.7, 1, 1], 'cost_mult': 0.9, 'hold_h': 1.5, 'alpha': 0.3},
}
PHI = 0.5   # П: середній дефіцит продуктивності нового працівника в період адаптації
BASE = 'базовий умовний'


def econ(a, sc, over=None, horizon=T, rate=RATE, arch=None):
    """Фінансовий і економічний потоки та NPV (формули (4)-(5) статті 3). Тіло функції - з run_ch3.py без змін;
    додано лише параметр arch для заміни параметрів умовного підприємства в калькуляторі."""
    p = dict((arch or ARCH)[a])
    s = {k: (v[a] if isinstance(v, dict) else v) for k, v in SCEN[sc].items()}
    if over:
        for k, v in over.items():
            if k in s:
                s[k] = v
            else:
                p[k] = v
    check_share('rho', s['rho'])
    check_share('alpha', s['alpha'])
    check_rate(rate)
    w = p['w']
    wk = w * K_OVH
    wm = w * M_EXP * K_OVH
    n_cov = p['h'] * p['L'] * p['s_cov']
    b1 = n_cov * s['dD'] * PHI * 8 * wk
    b2 = n_cov * s['dHm'] * wm
    b3 = p['L_cov'] * s['ds'] * SHIFTS / 60 * wk
    b4 = p['E0'] * p['err_cost'] * s['err_red']
    capture0 = p['holders'] * 20 * wm                 # початкова фіксація знань носіями
    training = p['L'] * 2 * wk                        # навчання персоналу (робочий час)
    coord = p['coord_fte'] * FTE_H * wm               # координатор знань
    hold = p['holders'] * s['hold_h'] * 12 * wm       # підтримка і верифікація знань носіями
    cm = s['cost_mult']
    one = (p['setup'] + p['devices'] + capture0 + training) * cm
    rec = (p['platform'] + coord + hold) * cm
    one_cash = (p['setup'] + p['devices'] + s['alpha'] * capture0) * cm
    rec_cash = (p['platform'] + s['alpha'] * (coord + hold)) * cm
    ramp = (s['ramp'] + [s['ramp'][-1]] * 10)[:horizon]
    tv = [0.0] + [(b1 + b2 + b3) * r for r in ramp]
    cash4 = [0.0] + [b4 * r for r in ramp]
    costs = [one] + [rec] * horizon
    costs_cash = [one_cash] + [rec_cash] * horizon
    fin = [s['rho'] * tv[t] + cash4[t] - costs_cash[t] for t in range(horizon + 1)]
    eco = [tv[t] + cash4[t] - costs[t] for t in range(horizon + 1)]
    pv_cost = npv(costs, rate)
    pv_cash = npv(costs_cash, rate)
    return {'b1': b1, 'b2': b2, 'b3': b3, 'b4': b4, 'one': one, 'rec': rec, 'one_cash': one_cash,
            'rec_cash': rec_cash, 'n_cov': n_cov, 'capture0': capture0, 'training': training, 'coord': coord,
            'hold': hold, 'tv': tv, 'cash4': cash4, 'costs': costs, 'costs_cash': costs_cash, 'fin': fin, 'eco': eco,
            'npv_fin': npv(fin, rate), 'npv_eco': npv(eco, rate), 'pv_cost': pv_cost, 'pv_cash': pv_cash,
            'roi_fin': roi(npv(fin, rate), pv_cash), 'roi_eco': roi(npv(eco, rate), pv_cost),
            'pb_fin': discounted_payback(fin, rate), 'pb_eco': discounted_payback(eco, rate),
            'pb_fin_stable': payback_info(fin, rate)['stable'], 'pb_eco_stable': payback_info(eco, rate)['stable'],
            'cum_fin': cumulative_discounted(fin, rate), 'cum_eco': cumulative_discounted(eco, rate),
            'rho': s['rho']}


def switching_values(a, over=None, arch=None, rate=RATE, sc=BASE):
    """Граничні значення коефіцієнта реалізації і скорочення пошуку, за яких фінансова NPV дорівнює нулю.
    sc - сценарій, до якого належать припущення over (за замовчуванням базовий, як у дисертації)."""
    base = dict(over or {})
    f = lambda k: (lambda x: econ(a, sc, {**base, k: x}, rate=rate, arch=arch)['npv_fin'])
    return {'rho': bisect_zero(f('rho'), 0.0, 1.0), 'ds': bisect_zero(f('ds'), 0.0, 60.0)}


TORNADO_PARAMS = [('rho', 'Коефіцієнт реалізації вивільненого часу'), ('ds', 'Скорочення часу пошуку, хв на зміну'),
                  ('dD', 'Скорочення адаптації, днів'), ('dHm', 'Економія годин наставника'),
                  ('err_red', 'Зменшення повторюваних помилок, частка'), ('cost_mult', 'Множник витрат'),
                  ('ramp', 'Темп освоєння'), ('hold_h', 'Години носіїв знань на підтримку, на місяць'),
                  ('alpha', 'Частка внутрішнього часу, оплачувана додатково')]


def tornado(a, arch=None, over=None):
    """Однофакторна чутливість фінансової NPV: кожен параметр від песимістичного до оптимістичного значення.
    Точка відліку - базовий сценарій; over - змінені в калькуляторі припущення цієї точки відліку (без over -
    вихідні припущення дисертації). Параметр, який варіюють, замінює відповідне значення over."""
    over = dict(over or {})
    rows = []
    for k, label in TORNADO_PARAMS:
        lo_v = SCEN['песимістичний'][k]
        hi_v = SCEN['оптимістичний'][k]
        lo_v = lo_v[a] if isinstance(lo_v, dict) else lo_v
        hi_v = hi_v[a] if isinstance(hi_v, dict) else hi_v
        rows.append({'param': label, 'npv_lo': econ(a, BASE, {**over, k: lo_v}, arch=arch)['npv_fin'],
                     'npv_hi': econ(a, BASE, {**over, k: hi_v}, arch=arch)['npv_fin']})
    n_r_lo = econ(a, BASE, over or None, rate=0.06, arch=arch)['npv_fin']
    n_r_hi = econ(a, BASE, over or None, rate=0.16, arch=arch)['npv_fin']
    rows.append({'param': 'Реальна ставка дисконтування', 'npv_lo': n_r_hi, 'npv_hi': n_r_lo})
    for r in rows:
        r['swing'] = abs(r['npv_hi'] - r['npv_lo'])
    rows.sort(key=lambda x: -x['swing'])
    return rows


# ================================================================== варіанти механізму (expand_ch3.py)
SC = ['песимістичний', 'базовий умовний', 'оптимістичний']
ALT = {
    '0': {'name': 'Незмінний стан', 'b': [0, 0, 0, 0], 'one': 0, 'rec': 0},
    '1': {'name': 'Регламентоване сховище без ШІ', 'b': [.60, .55, .55, .70], 'one': .50, 'rec': .50},
    '2': {'name': 'Обмежене впровадження з ШІ', 'b': [.65, .65, .60, .65], 'one': .60, 'rec': .60},
    '3': {'name': 'Повна конфігурація механізму', 'b': [1, 1, 1, 1], 'one': 1, 'rec': 1},
}


def alt_npv(e, s, a, r, mode):
    h = len(e['fin']) - 1
    ramp = (s['ramp'] + [s['ramp'][-1]] * h)[:h]
    b = [e[f'b{i+1}'] * a['b'][i] for i in range(4)]
    cash = mode == 'fin'
    gross = (s['rho'] if cash else 1) * sum(b[:3]) + b[3]
    one = e['one_cash' if cash else 'one'] * a['one']
    rec = e['rec_cash' if cash else 'rec'] * a['rec']
    return npv([-one] + [gross * x - rec for x in ramp], r)


def variants(a, arch=None):
    """NPV варіантів механізму за сценаріями, найгірший результат і найбільша втрачена можливість (мінімакс)."""
    out = {}
    m = {k: {} for k in ALT}
    for k, al in ALT.items():
        for sc in SC:
            e = econ(a, sc, arch=arch)
            s = {kk: (v[a] if isinstance(v, dict) else v) for kk, v in SCEN[sc].items()}
            m[k][sc] = {'fin': alt_npv(e, s, al, RATE, 'fin'), 'eco': alt_npv(e, s, al, RATE, 'eco')}
    best = {sc: max(m[k][sc]['fin'] for k in ALT) for sc in SC}
    for k in ALT:
        out[k] = {'name': ALT[k]['name'], 'npv': m[k], 'worst': min(m[k][sc]['fin'] for sc in SC),
                  'max_regret': max(best[sc] - m[k][sc]['fin'] for sc in SC)}
    return out


# ================================================================== порогова умова ШІ (practical_validation_v4.py)
AI_EXAMPLE = {'Q': 400, 't0': 12, 't1': 7, 'C': 300, 'rho': 0.40, 'I0': 60000, 'O': 30000, 'r': 0.10, 'T': 5}


def annuity(r, T):
    return sum((1 + r) ** -t for t in range(1, T + 1))


def ai_increment(Q, dt, C, rho, I0, O, r, T, ramp=None, extra=0.0):
    H = 12 * Q * dt / 60
    V = H * C
    B = V * rho
    ramp = ramp or [1.0] * T
    flows = [-I0] + [B * ramp[t - 1] - O - extra for t in range(1, T + 1)]
    return {'H': H, 'V': V, 'B': B, 'net': B - O - extra, 'npv': npv(flows, r), 'payback': discounted_payback(flows, r)}


def dt_min(Q, C, rho, I0, O, r, T, extra=0.0, ramp=None):
    """Мінімальне скорочення часу на запит (хв), за якого приріст NPV дорівнює нулю (формула (6) статті 3)."""
    ramp = ramp or [1.0] * T
    a = sum(ramp[t - 1] * (1 + r) ** -t for t in range(1, T + 1))
    return 5 * (I0 + (O + extra) * annuity(r, T)) / (rho * C * Q * a)


# ================================================================== правила рішення (табл. 3.25)
DECISION_RULES = {
    1: ("Умови запуску чи обов’язкові вимоги безпеки не виконано або їх стан невідомий", "Не розширювати до усунення порушень"),
    2: ("Не визначено індекс або хоча б одну чисту приведену вартість", "Зібрати дані, працювати в наявних межах"),
    3: ("Обидві чисті приведені вартості від’ємні", "Не розширювати, обрати дешевший варіант або обґрунтувати обов’язковий захід"),
    4: ("Фінансова від’ємна, економічна невід’ємна", "Розширювати після затвердженого плану використання вивільненого часу і повторного розрахунку"),
    5: ("Фінансова невід’ємна, економічна від’ємна", "Переглянути оцінку вартості внутрішнього часу"),
    6: ("Обидві невід’ємні, індекс понад 50 %, погіршення не усунено", "Усунути причини погіршень і повторити вимірювання"),
    7: ("Обидві невід’ємні, індекс понад 75 %, погіршень немає", "Закріпити механізм і поширити на наступні пріоритетні процеси"),
    8: ("Обидві невід’ємні, індекс понад 50 до 75 %, погіршень немає", "Поширити на наступні пріоритетні процеси"),
    9: ("Обидві невід’ємні, індекс понад 25 до 50 %", "Скоригувати групи з найнижчим індексом і повторити етап"),
    10: ("Обидві невід’ємні, індекс до 25 % включно", "Знайти розрив ланцюга результатів, повторити етап, змінити варіант або зупинити пілот"),
}


def decide(gates_ok, defined, npv_f, npv_e, irt_v, deteriorations):
    """Номер кроку табл. 3.25, який спрацьовує першим (кроки перевіряють у наперед визначеному порядку)."""
    if not gates_ok:
        return 1
    if not defined:
        return 2
    if npv_f < 0 and npv_e < 0:
        return 3
    if npv_f < 0 <= npv_e:
        return 4
    if npv_e < 0 <= npv_f:
        return 5
    if irt_v > 0.5 and deteriorations:
        return 6
    if irt_v > 0.75:
        return 7
    if irt_v > 0.5:
        return 8
    if irt_v > 0.25:
        return 9
    return 10


def _finite(x):
    return x is not None and not isinstance(x, bool) and isinstance(x, (int, float)) and math.isfinite(x)


def irt_for_decision(irt_value, bounds=None):
    """Значення індексу, за яким обирають крок табл. 3.25. Якщо межі індексу за неповних даних належать різним
    рівням, застосовують правило для нижчого рівня (текст після табл. 3.25), тобто нижню межу."""
    if not _finite(irt_value):
        return None
    if bounds and all(_finite(b) for b in bounds) and irt_level(bounds[0]) != irt_level(bounds[1]):
        return bounds[0]
    return irt_value


def decide_checked(gates_ok, npv_f, npv_e, irt_v, deteriorations, defined=True):
    """decide() з перевіркою входів: відсутнє (None), нескінченне чи NaN значення індексу або будь-якої NPV
    означає "не визначено" (крок 2); невідомий стан умов запуску (None) прирівнюється до невиконання (крок 1).
    Значення порівнюються з повною точністю (без округлення для показу). Повертає (крок, пояснення)."""
    if gates_ok is not True:
        return 1, "умови запуску не підтверджено" if gates_ok is None else "умови запуску не виконано"
    missing = [n for n, v in (("фінансова NPV", npv_f), ("економічна NPV", npv_e), ("індекс результативності", irt_v))
               if not _finite(v)]
    if not defined or missing:
        return 2, "не визначено: " + (", ".join(missing) if missing else "дані неповні")
    if not 0 <= irt_v <= 1:
        raise ValueError("індекс результативності має належати [0; 1]")
    return decide(True, True, float(npv_f), float(npv_e), float(irt_v), bool(deteriorations)), ""


def copy_arch():
    """Змінна копія параметрів умовних підприємств для калькулятора (вихідні значення не змінюються)."""
    return copy.deepcopy(ARCH)
