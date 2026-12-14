# -*- coding: utf-8 -*-
"""Розрахунки розділу 3. Запуск: python3 -I management_models/run_ch3.py
Вихід: management_models/out/ch3_results.json і ch3_results_log.txt.

УВАГА: архетипи А і Б є ілюстративними (І); їхні параметри - сценарні припущення (П), крім
позначених як офіційна статистика (О) або розрахунок автора на ній (РА). Це не дані підприємств.
Кейс ІТ-компанії тут не розраховується: його вхідні дані очікуються від автора.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from kg_models import *  # noqa

OUT = os.path.join(HERE, 'out')
os.makedirs(OUT, exist_ok=True)
log = []

def L(*a):
    s = ' '.join(str(x) for x in a)
    log.append(s)

R = {'meta': {'date': '2026-12-10', 'note': 'Ілюстративні архетипи; не дані підприємств'}}

# ================================================================== 1. Готовність
PROFILE = {
    'A': {'S1': .5, 'S2': 0, 'S3': .5, 'S4': 0, 'D1': .5, 'D2': 0, 'D3': .5, 'D4': 0,
          'P1': .5, 'P2': .5, 'P3': 0, 'P4': .5, 'H1': .5, 'H2': 0, 'H3': 0, 'H4': .5,
          'F1': .5, 'F2': .5, 'F3': 0, 'F4': 0, 'G1': .5, 'G2': 0, 'G3': 0, 'G4': .5},
    'B': {'S1': 1, 'S2': .5, 'S3': 1, 'S4': .5, 'D1': .5, 'D2': .5, 'D3': .5, 'D4': .5,
          'P1': .5, 'P2': 1, 'P3': .5, 'P4': .5, 'H1': .5, 'H2': .5, 'H3': .5, 'H4': 0,
          'F1': 1, 'F2': .5, 'F3': .5, 'F4': 0, 'G1': .5, 'G2': 0, 'G3': .5, 'G4': .5},
}
for a in PROFILE:
    PROFILE[a] = {k: float(v) for k, v in PROFILE[a].items()}

AFFECTED = ['S2', 'D4', 'P2', 'H3', 'F4', 'G3']   # показники, на які діє механізм за виконання умов
SCEN_RULES = {
    'негативний': [('H2', -0.5), ('H4', -0.5)],
    'песимістичний': [],
    'базовий умовний': [(i, 0.5) for i in AFFECTED],
    'оптимістичний': [(i, 1.0) for i in AFFECTED] + [('H2', 0.5), ('G2', 0.5)],
}
R['readiness'] = {}
for a, prof in PROFILE.items():
    v0, c0 = kg(prof)
    res = {'before': {'kg': v0, 'level': level(v0), 'comp': c0, 'bottlenecks': bottlenecks(c0),
                      'gates_closed': gates_closed(prof)},
           'weights': weight_sensitivity(prof), 'scenarios': {}}
    L('Готовність', a, 'КГ до =', round(v0, 5), level(v0), c0, 'вузькі місця', bottlenecks(c0), 'закриті умови', gates_closed(prof))
    for sc, rules in SCEN_RULES.items():
        p1 = apply_rules(prof, rules)
        v1, c1 = kg(p1)
        changed = {k: (prof[k], p1[k]) for k in prof if prof[k] != p1[k]}
        res['scenarios'][sc] = {'kg': v1, 'level': level(v1), 'comp': c1, 'bottlenecks': bottlenecks(c1),
                                'gates_closed': gates_closed(p1), 'changed': changed, 'delta': v1 - v0}
        L('  ', sc, round(v1, 5), level(v1), 'Δ=', round(v1 - v0, 5), 'вузькі', bottlenecks(c1), 'змінено', changed)
    L('  чутливість ваг', res['weights'])
    R['readiness'][a] = res

# неповна діагностика (v3): ілюстративна модифікація профілю Б, невідомі H4, G1, G3; порожня анкета
INCOMPLETE_B = dict(PROFILE['B'])
for k in ('H4', 'G1', 'G3'):
    INCOMPLETE_B[k] = None
R['readiness_incomplete'] = {'B_partial': kg_bounds(INCOMPLETE_B), 'empty': kg_bounds({}),
                             'B_partial_midpoint_fill': kg({k: (0.5 if v is None else v) for k, v in INCOMPLETE_B.items()})[0]}
L('Неповна діагностика Б (H4, G1, G3 невідомі):', R['readiness_incomplete']['B_partial'])

# ================================================================== 2. ІПП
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
R['ipp'] = {}
for a, ps in PROCESSES.items():
    rob = ipp_weight_robustness(ps, NEED_W, FEAS_W)
    rows = []
    for name, v in ps.items():
        n_, f_ = ipp(v['need'], NEED_W), ipp(v['feas'], FEAS_W)
        q_nosafe = quadrant(n_, f_, False)
        rows.append({'process': name, 'need_scores': list(v['need'].values()), 'feas_scores': list(v['feas'].values()),
                     'need': n_, 'feas': f_, 'safety': v['safety'], 'quadrant': quadrant(n_, f_, v['safety']),
                     'quadrant_without_safety': q_nosafe, 'robust': rob[name]})
        L('ІПП', a, name, round(n_, 3), round(f_, 3), quadrant(n_, f_, v['safety']), q_nosafe, 'стійкість', rob[name])
    R['ipp'][a] = rows

# ================================================================== 3. Критичність знань (архетип Б)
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
R['knowledge'] = []
b5 = {'independent': 0.0, 'frechet_low': 0.0, 'frechet_high': 0.0, 'common_event': 0.0}
for name, (cq, rt, tc), qs, c0_, a0_, c1_, a1_, safety, Lk in KOBJ:
    V = significance(cq, rt, tc)
    r0 = loss_risk(qs, c0_, a0_, COMMON)
    r1 = loss_risk(qs, c1_, a1_, COMMON)
    row = {'object': name, 'V': V, 'n': len(qs), 'qs': qs, 'safety': safety, 'Lk': Lk,
           'e0': r0['e'], 'e1': r1['e'], 'deficit': r0['deficit'],
           'R0': {k: r0[k] for k in b5}, 'R1': {k: r1[k] for k in b5},
           'IKZ0': V * r0['independent'], 'IKZ0_hi': V * r0['frechet_high'],
           'IKZ1': V * r1['independent'], 'IKZ1_hi': V * r1['frechet_high']}
    if not r0['deficit']:
        for k in b5:
            b5[k] += (r0[k] - r1[k]) * Lk
    R['knowledge'].append(row)
    L('Знання', name, 'V=', round(V, 3), 'n=', len(qs), 'e0=', round(r0['e'], 3), 'e1=', round(r1['e'], 3),
      'R0 нез.=', round(r0['independent'], 4), 'межі', round(r0['frechet_low'], 4), round(r0['frechet_high'], 4),
      'спільна', round(r0['common_event'], 4), '| R1 нез.=', round(r1['independent'], 4), 'верх', round(r1['frechet_high'], 4))
R['b5_expected_avoided'] = b5
L('B5 (окремо від NPV), очікувані уникнуті втрати за рік, грн:', {k: round(v) for k, v in b5.items()})

# ================================================================== 4. Результативність (ілюстрація, архетип Б)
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
R['effectiveness'] = {'groups': {}, 'rows': []}
gidx = {}
for g, rows in EFF.items():
    rr = []
    for name, b, a, t, d in rows:
        p = progress(b, a, t, d)
        rr.append(p)
        R['effectiveness']['rows'].append({'group': g, 'indicator': name, 'b': b, 'a': a, 't': t, 'dir': d, **p})
        L('Результативність', g, name, b, a, t, p)
    gidx[g] = group_index(rr)
R['effectiveness']['groups'] = gidx
_gr = {}
for _row in R['effectiveness']['rows']:
    _gr.setdefault(_row['group'], []).append(_row)
_gb, _ib = irt_bounds(_gr)
R['effectiveness']['group_bounds'] = _gb
R['effectiveness']['irt_bounds'] = _ib
L('Межі груп і ІРТ за повним набором показників:', _gb, _ib)
val = irt(gidx)
R['effectiveness']['irt'] = val
R['effectiveness']['irt_level'] = irt_level(val)
L('Групи', gidx, 'ІРТ', val, irt_level(val))

# ================================================================== 5. Економіка
SHIFTS = 240            # П: змін на рік на одного працівника
FTE_H = 1976            # П: річний фонд робочого часу, год
K_OVH = 1.22            # П: коефіцієнт витрат на оплату праці з нарахуваннями
M_EXP = 1.3             # П: коефіцієнт оплати досвідчених працівників (наставники, носії знань)
RATE = 0.10             # П: реальна ставка дисконтування (постійні ціни 2025 р.)
T = 5                   # П: горизонт, років (чутливість: 3 і 7)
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

def econ(a, sc, over=None, horizon=T, rate=RATE):
    p = dict(ARCH[a])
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
    # економічні витрати: зовнішні платежі + альтернативна вартість внутрішнього часу
    one = (p['setup'] + p['devices'] + capture0 + training) * cm
    rec = (p['platform'] + coord + hold) * cm
    # фінансові витрати: лише додаткові грошові платежі (зовнішні + доплати частки alpha за роботу зі знаннями)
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

R['economics'] = {'params': {'SHIFTS': SHIFTS, 'FTE_H': FTE_H, 'K_OVH': K_OVH, 'M_EXP': M_EXP, 'RATE': RATE,
                             'T': T, 'PHI': PHI, 'ARCH': ARCH, 'SCEN': SCEN}, 'results': {}, 'switch': {},
                  'tornado': {}, 'checks': []}
for a in ARCH:
    R['economics']['results'][a] = {}
    for sc in SCEN:
        e = econ(a, sc)
        R['economics']['results'][a][sc] = e
        L('Економіка', a, sc, 'B1..B4', [round(e[k]) for k in ('b1', 'b2', 'b3', 'b4')], 'разові', round(e['one']),
          'поточні', round(e['rec']), 'грош. разові', round(e['one_cash']), 'грош. поточні', round(e['rec_cash']), 'NPV фін', round(e['npv_fin']), 'NPV екон', round(e['npv_eco']),
          'ROI фін', round(e['roi_fin'], 3), 'окупн. фін', e['pb_fin'], 'екон', e['pb_eco'])
    # граничні значення (базовий умовний сценарій)
    sw = {}
    sw['rho'] = bisect_zero(lambda x: econ(a, 'базовий умовний', {'rho': x})['npv_fin'], 0.0, 1.0)
    sw['ds'] = bisect_zero(lambda x: econ(a, 'базовий умовний', {'ds': x})['npv_fin'], 0.0, 60.0)
    sw['cost_mult'] = bisect_zero(lambda x: econ(a, 'базовий умовний', {'cost_mult': x})['npv_fin'], 0.05, 3.0)
    sw['alpha'] = bisect_zero(lambda x: econ(a, 'базовий умовний', {'alpha': x})['npv_fin'], 0.0, 1.0)
    # якщо порогу немає на допустимому інтервалі [0;1], фіксується знак NPV на межах
    sw['alpha_bounds_npv'] = [econ(a, 'базовий умовний', {'alpha': 0.0})['npv_fin'],
                              econ(a, 'базовий умовний', {'alpha': 1.0})['npv_fin']]
    sw['rho_bounds_npv'] = [econ(a, 'базовий умовний', {'rho': 0.0})['npv_fin'],
                            econ(a, 'базовий умовний', {'rho': 1.0})['npv_fin']]
    sw['ds_eco'] = bisect_zero(lambda x: econ(a, 'базовий умовний', {'ds': x})['npv_eco'], 0.0, 60.0)
    sw['horizon_fin'] = next((h for h in range(1, 11) if econ(a, 'базовий умовний', horizon=h)['npv_fin'] >= 0), None)
    sw['horizon_eco'] = next((h for h in range(1, 11) if econ(a, 'базовий умовний', horizon=h)['npv_eco'] >= 0), None)
    sw['npv_fin_T3'] = econ(a, 'базовий умовний', horizon=3)['npv_fin']
    sw['npv_fin_T7'] = econ(a, 'базовий умовний', horizon=7)['npv_fin']
    sw['npv_eco_T3'] = econ(a, 'базовий умовний', horizon=3)['npv_eco']
    sw['npv_eco_T7'] = econ(a, 'базовий умовний', horizon=7)['npv_eco']
    R['economics']['switch'][a] = sw
    L('Граничні значення', a, sw)
    # торнадо: кожен параметр від песимістичного до оптимістичного значення, інші базові
    base = econ(a, 'базовий умовний')['npv_fin']
    tor = []
    for k, label in [('rho', 'Коефіцієнт реалізації вивільненого часу'), ('ds', 'Скорочення часу пошуку, хв на зміну'),
                     ('dD', 'Скорочення адаптації, днів'), ('dHm', 'Економія годин наставника'),
                     ('err_red', 'Зменшення повторюваних помилок, частка'), ('cost_mult', 'Множник витрат'),
                     ('ramp', 'Темп освоєння'), ('hold_h', 'Години носіїв знань на підтримку, на місяць'),
                     ('alpha', 'Частка внутрішнього часу, оплачувана додатково')]:
        lo_v = SCEN['песимістичний'][k]
        hi_v = SCEN['оптимістичний'][k]
        lo_v = lo_v[a] if isinstance(lo_v, dict) else lo_v
        hi_v = hi_v[a] if isinstance(hi_v, dict) else hi_v
        n_lo = econ(a, 'базовий умовний', {k: lo_v})['npv_fin']
        n_hi = econ(a, 'базовий умовний', {k: hi_v})['npv_fin']
        tor.append({'param': label, 'lo_value': lo_v, 'hi_value': hi_v, 'npv_lo': n_lo, 'npv_hi': n_hi,
                    'swing': abs(n_hi - n_lo)})
    n_r_lo = econ(a, 'базовий умовний', rate=0.06)['npv_fin']
    n_r_hi = econ(a, 'базовий умовний', rate=0.16)['npv_fin']
    tor.append({'param': 'Реальна ставка дисконтування', 'lo_value': 0.16, 'hi_value': 0.06,
                'npv_lo': n_r_hi, 'npv_hi': n_r_lo, 'swing': abs(n_r_lo - n_r_hi)})
    tor.sort(key=lambda x: -x['swing'])
    R['economics']['tornado'][a] = {'base': base, 'rows': tor}
    for t_ in tor:
        L('  торнадо', a, t_['param'], round(t_['npv_lo']), round(t_['npv_hi']))

# перевірка впорядкованості сценаріїв за напрямом кожного показника
DIRS = {'npv_fin': +1, 'npv_eco': +1, 'roi_fin': +1, 'one': -1, 'rec': -1, 'one_cash': -1, 'rec_cash': -1, 'b1': +1, 'b2': +1, 'b3': +1, 'b4': +1}
for a in ARCH:
    rs = R['economics']['results'][a]
    for k, d in DIRS.items():
        vals = [rs[s][k] for s in ('песимістичний', 'базовий умовний', 'оптимістичний')]
        ok = all((vals[i + 1] - vals[i]) * d >= -1e-9 for i in range(2))
        R['economics']['checks'].append({'arch': a, 'metric': k, 'ordered': ok})
        if not ok:
            L('ПОРУШЕННЯ ВПОРЯДКОВАНОСТІ', a, k, vals)
L('Перевірок впорядкованості:', len(R['economics']['checks']), 'порушень:',
  sum(1 for c in R['economics']['checks'] if not c['ordered']))

# чутливість фінансового результату архетипу Б до врахування статті B5 (очікувані уникнуті втрати
# від недоступності знань); у базовий розрахунок B5 не входить, темп освоєння як у базовому сценарії
eB = econ('B', 'базовий умовний')
ramp_b = (SCEN['базовий умовний']['ramp'] + [SCEN['базовий умовний']['ramp'][-1]] * 10)[:T]
R['economics']['b5_sensitivity'] = {}
for k_, v_ in R['b5_expected_avoided'].items():
    pv_b5 = npv([0.0] + [v_ * r for r in ramp_b], RATE)
    R['economics']['b5_sensitivity'][k_] = {'b5_per_year': v_, 'pv_b5': pv_b5,
                                           'npv_fin_with_b5': eB['npv_fin'] + pv_b5,
                                           'npv_eco_with_b5': eB['npv_eco'] + pv_b5}
    L('Чутливість до B5', k_, round(v_), 'PV', round(pv_b5), 'NPV фін з B5', round(eB['npv_fin'] + pv_b5))

with open(os.path.join(OUT, 'ch3_results.json'), 'w', encoding='utf-8') as f:
    json.dump(R, f, ensure_ascii=False, indent=1)
with open(os.path.join(OUT, 'ch3_results_log.txt'), 'w', encoding='utf-8') as f:
    f.write('\n'.join(log) + '\n')
print('\n'.join(log))
