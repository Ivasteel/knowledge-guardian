# -*- coding: utf-8 -*-
"""Обчислювальна перевірка методики розділу 3 (v4). Запуск: python3 -I management_models/practical_validation_v4.py
Вихід: management_models/out/v4_validation/ (results.json, *.csv, log.txt).

Три експерименти:
 1. Застосування методики до умовної знаннєємної ІТ-компанії В (порівняння з умовними підприємствами А і Б).
 2. Повний перебір 27 доповнень неповного профілю (H4, G1, G3 невідомі) і порівняння правил рішення.
 3. Приріст економічної цінності штучного інтелекту: регламентоване сховище без ШІ проти того самого
    механізму з інтелектуальним структуруванням і пошуком.

Типи даних (Р-26): О - офіційна статистика; П - сценарне припущення автора; РА - розрахунок автора; І - умовне
значення. Жодне значення не є даними підприємства, жодна оцінка не належить конкретній компанії."""
import csv
import json
import os
import sys
from fractions import Fraction
from itertools import product

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from kg_models import (WEIGHTS, COMPONENTS, kg, level, bottlenecks, gates_closed, kg_bounds, ipp, quadrant,  # noqa
                       ipp_weight_robustness, significance, loss_risk, progress, group_index, irt, irt_level,
                       irt_bounds, npv, discounted_payback, cumulative_discounted, roi)

OUT = os.path.join(HERE, 'out', 'v4_validation')
os.makedirs(OUT, exist_ok=True)
BASE = json.load(open(os.path.join(HERE, 'out', 'ch3_results.json'), encoding='utf-8'))
SUMMARY_V3 = json.load(open(os.path.join(HERE, 'out', 'v3', 'summary.json'), encoding='utf-8'))
LOG = []


def L(*a):
    LOG.append(' '.join(str(x) for x in a))


def write_csv(name, rows):
    with open(os.path.join(OUT, name), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


R = {'meta': {'note': 'Умовні розрахунки для перевірки методики; не дані підприємств і не результати впровадження.',
              'provenance': {'О': 'офіційна статистика', 'П': 'сценарне припущення автора',
                             'РА': 'розрахунок автора', 'І': 'умовне значення'}}}

# ===================================================================== економічна модель розділу 3.3
# Та сама модель, що й у run_ch3.py (формули 3.21-3.30); відтворення результатів для А і Б перевіряється нижче.
P = BASE['economics']['params']


def econ(p, s, horizon=None, rate=None):
    horizon = horizon or P['T']
    rate = P['RATE'] if rate is None else rate
    w = p['w']
    wk = w * P['K_OVH']
    wm = w * P['M_EXP'] * P['K_OVH']
    n_cov = p['h'] * p['L'] * p['s_cov']
    b1 = n_cov * s['dD'] * P['PHI'] * 8 * wk
    b2 = n_cov * s['dHm'] * wm
    b3 = p['L_cov'] * s['ds'] * P['SHIFTS'] / 60 * wk
    b4 = p['E0'] * p['err_cost'] * s['err_red']
    capture0 = p['holders'] * 20 * wm
    training = p['L'] * 2 * wk
    coord = p['coord_fte'] * P['FTE_H'] * wm
    hold = p['holders'] * s['hold_h'] * 12 * wm
    cm = s['cost_mult']
    one = (p['setup'] + p['devices'] + capture0 + training) * cm
    rec = (p['platform'] + coord + hold) * cm
    one_cash = (p['setup'] + p['devices'] + s['alpha'] * capture0) * cm
    rec_cash = (p['platform'] + s['alpha'] * (coord + hold)) * cm
    ramp = (s['ramp'] + [s['ramp'][-1]] * 10)[:horizon]
    tv = [0.0] + [(b1 + b2 + b3) * x for x in ramp]
    cash4 = [0.0] + [b4 * x for x in ramp]
    fin = [s['rho'] * tv[t] + cash4[t] - ([one_cash] + [rec_cash] * horizon)[t] for t in range(horizon + 1)]
    eco = [tv[t] + cash4[t] - ([one] + [rec] * horizon)[t] for t in range(horizon + 1)]
    return {'b1': b1, 'b2': b2, 'b3': b3, 'b4': b4, 'one': one, 'rec': rec, 'one_cash': one_cash,
            'rec_cash': rec_cash, 'npv_fin': npv(fin, rate), 'npv_eco': npv(eco, rate),
            'pb_fin': discounted_payback(fin, rate), 'pb_eco': discounted_payback(eco, rate),
            'roi_fin': roi(npv(fin, rate), npv([one_cash] + [rec_cash] * horizon, rate))}


def scen(name, arch):
    return {k: (v[arch] if isinstance(v, dict) else v) for k, v in P['SCEN'][name].items()}


for a in 'AB':
    for sc in ('песимістичний', 'базовий умовний', 'оптимістичний'):
        e = econ(P['ARCH'][a], scen(sc, a))
        ref = BASE['economics']['results'][a][sc]
        assert abs(e['npv_fin'] - ref['npv_fin']) < 1e-6 and abs(e['npv_eco'] - ref['npv_eco']) < 1e-6, (a, sc)
L('Економічна модель відтворює результати run_ch3.py для А і Б у трьох сценаріях')

# ===================================================================== ЕКСПЕРИМЕНТ 1. Умовна ІТ-компанія В
# Профіль готовності (П, І): розвинена цифрова інфраструктура і процеси, помірна фінансова складова (немає
# практики оцінки економічного ефекту F4 = 0), часткові правила щодо ризиків штучного інтелекту.
IT_PROFILE = {'S1': 1, 'S2': .5, 'S3': 1, 'S4': .5, 'D1': 1, 'D2': 1, 'D3': 1, 'D4': .5,
              'P1': 1, 'P2': .5, 'P3': 1, 'P4': 1, 'H1': 1, 'H2': 1, 'H3': .5, 'H4': .5,
              'F1': .5, 'F2': .5, 'F3': 1, 'F4': 0, 'G1': 1, 'G2': .5, 'G3': .5, 'G4': .5}
IT_PROFILE = {k: float(v) for k, v in IT_PROFILE.items()}
kg_c, comp_c = kg(IT_PROFILE)
ready_c = {'kg': kg_c, 'level': level(kg_c), 'comp': comp_c, 'bottlenecks': bottlenecks(comp_c),
           'gates_closed': gates_closed(IT_PROFILE)}
L('ІТ-компанія: КГ_ШІ', kg_c, level(kg_c), comp_c, 'вузькі', ready_c['bottlenecks'], 'закриті умови', ready_c['gates_closed'])

# Процеси (бали 1-5 за таблицею критеріїв ІПП; П): потреба N1-N5, здійсненність F1-F4
NEED_W = {'N1': .2, 'N2': .2, 'N3': .2, 'N4': .2, 'N5': .2}
FEAS_W = {'F1': .25, 'F2': .25, 'F3': .25, 'F4': .25}


def proc(need, feas, safety=False):
    return {'need': dict(zip(['N1', 'N2', 'N3', 'N4', 'N5'], need)),
            'feas': dict(zip(['F1', 'F2', 'F3', 'F4'], feas)), 'safety': safety}


IT_PROCESSES = {
    'Адаптація нових працівників': proc((4, 4, 3, 3, 3), (4, 5, 3, 4)),
    'Пошук технічної та операційної інформації': proc((4, 3, 5, 2, 3), (4, 5, 4, 4)),
    'Усунення повторюваних інцидентів': proc((5, 4, 4, 5, 4), (4, 5, 3, 3)),
    'Передавання знань між фахівцями': proc((4, 5, 3, 3, 4), (3, 4, 2, 4)),
    'Підготовка і підтримання операційних інструкцій': proc((3, 2, 4, 3, 2), (4, 5, 3, 5)),
    'Збереження експертизи під час кадрових змін': proc((5, 5, 2, 4, 5), (2, 4, 2, 4)),
}
rob_c = ipp_weight_robustness(IT_PROCESSES, NEED_W, FEAS_W)
ipp_c = []
for name, v in IT_PROCESSES.items():
    n_, f_ = ipp(v['need'], NEED_W), ipp(v['feas'], FEAS_W)
    ipp_c.append({'process': name, 'need_scores': list(v['need'].values()), 'feas_scores': list(v['feas'].values()),
                  'need': n_, 'feas': f_, 'group': quadrant(n_, f_, v['safety']), 'robust': rob_c[name]})
    L('  ІПП', name, round(n_, 3), round(f_, 3), quadrant(n_, f_), rob_c[name])

# Знання (вагомість за трьома ознаками; q - умовні річні ймовірності вибуття, П; рівень звільнень виду
# діяльності J 24,9 % - табл. 3.1, О - лише орієнтир; c, a - покриття і доступність до/після, П)
COMMON = 0.05
IT_KNOWLEDGE = [
    ('Відновлення роботи продуктивного середовища після збою', (5, 4, 4), [0.30, 0.25], .30, .80, .80, .95),
    ('Архітектура і обмеження ключового програмного модуля', (5, 5, 5), [0.25], .20, .70, .70, .95),
    ('Порядок підготовки і розгортання випуску', (4, 3, 2), [0.30, 0.25, 0.20], .60, .90, .90, .95),
    ('Налаштування інтеграції з системами клієнтів', (4, 4, 4), [0.35], .10, .60, .60, .90),
]
know_c = []
for name, (cq, rt, tc), qs, c0, a0, c1, a1 in IT_KNOWLEDGE:
    V = significance(cq, rt, tc)
    r0, r1 = loss_risk(qs, c0, a0, COMMON), loss_risk(qs, c1, a1, COMMON)
    know_c.append({'object': name, 'V': V, 'n': len(qs), 'qs': qs, 'e0': r0['e'], 'e1': r1['e'],
                   'R0': {k: r0[k] for k in ('independent', 'frechet_low', 'frechet_high', 'common_event')},
                   'R1': {k: r1[k] for k in ('independent', 'frechet_low', 'frechet_high', 'common_event')},
                   'IKZ0_hi': V * r0['frechet_high'], 'IKZ1_hi': V * r1['frechet_high']})
    L('  Знання', name, 'V', round(V, 3), 'ІКЗ верх. до/після', round(V * r0['frechet_high'], 4), round(V * r1['frechet_high'], 4))

# Результативність (умовні базові, проєктні після змін і цільові значення; П, І)
IT_EFF = {
    'знаннєві': [('Частка критичних знань у верифікованих об’єктах, %', 25, 60, 70, +1),
                 ('Частка критичних знань з одним носієм, %', 45, 30, 25, -1),
                 ('Частка успішних пошуків у базі знань, %', 55, 75, 80, +1)],
    'кадрові': [('Час до самостійної роботи нового працівника, робочих днів', 40, 31, 30, -1),
                ('Години наставника на одного нового працівника', 60, 45, 40, -1),
                ('Частка працівників, які щотижня користуються базою знань, %', 30, 70, 70, +1)],
    'процесні': [('Повторювані інциденти, випадків на місяць', 8, 6, 5, -1),
                 ('Середній час відновлення після типового інциденту, хв', 120, 95, 90, -1),
                 ('Покриття критичних операцій інструкціями, %', 40, 70, 80, +1)],
    'економічні': [('Частка вивільненого часу, реалізована у грошовому ефекті, %', 0, 30, 40, +1),
                   ('Фактичні витрати пілоту, % від бюджету', 100, 100, 100, -1)],
}
eff_rows, gres = [], {}
for g, rows in IT_EFF.items():
    rr = []
    for name, b, a, t, d in rows:
        p_ = progress(b, a, t, d)
        rr.append(p_)
        eff_rows.append({'group': g, 'indicator': name, 'b': b, 'a': a, 't': t, 'dir': d, **p_})
    gres[g] = rr
gidx_c = {g: group_index(v) for g, v in gres.items()}
irt_c = irt(gidx_c)
L('  ІРТ', gidx_c, irt_c, irt_level(irt_c))

# Економіка (h і w - вид діяльності J, табл. 3.1, О; інші - П). Пристрої на робочих місцях не потрібні,
# налаштування дешевше через наявні репозиторії; ставка розрахунку та сценарії - як для А і Б.
IT_ARCH = {'L': 80, 'h': 0.284, 'w': 439.38, 's_cov': 0.6, 'L_cov': 50, 'E0': 96, 'err_cost': 6000,
           'holders': 10, 'setup': 60000, 'devices': 0, 'platform': 72000, 'coord_fte': 0.20}
econ_c = {sc: econ(IT_ARCH, scen(sc, 'B')) for sc in ('песимістичний', 'базовий умовний', 'оптимістичний')}
for sc, e in econ_c.items():
    L('  Економіка', sc, 'NPV фін', round(e['npv_fin']), 'екон', round(e['npv_eco']), 'окупн.', e['pb_fin'], e['pb_eco'])

cmp_rows = []
for code, label in (('A', 'А'), ('B', 'Б')):
    rd = BASE['readiness'][code]['before']
    e = BASE['economics']['results'][code]['базовий умовний']
    groups = [p['quadrant'] for p in BASE['ipp'][code]]
    cmp_rows.append({'enterprise': label, 'kg': rd['kg'], 'level': rd['level'], 'bottlenecks': len(rd['bottlenecks']),
                     'gates_closed': ', '.join(rd['gates_closed']) or 'немає', 'first_priority': groups.count('першочерговий'),
                     'processes': len(groups), 'npv_fin': e['npv_fin'], 'npv_eco': e['npv_eco'], 'pb_eco': e['pb_eco']})
groups_c = [p['group'] for p in ipp_c]
e = econ_c['базовий умовний']
cmp_rows.append({'enterprise': 'В', 'kg': kg_c, 'level': level(kg_c), 'bottlenecks': len(ready_c['bottlenecks']),
                 'gates_closed': ', '.join(ready_c['gates_closed']) or 'немає', 'first_priority': groups_c.count('першочерговий'),
                 'processes': len(groups_c), 'npv_fin': e['npv_fin'], 'npv_eco': e['npv_eco'], 'pb_eco': e['pb_eco']})
R['experiment1'] = {'profile': IT_PROFILE, 'readiness': ready_c, 'ipp': ipp_c, 'knowledge': know_c,
                    'effectiveness': {'rows': eff_rows, 'groups': gidx_c, 'irt': irt_c, 'irt_level': irt_level(irt_c)},
                    'economics': {'params': IT_ARCH, 'results': econ_c}, 'comparison': cmp_rows}
write_csv('exp1_processes.csv', [{k: v for k, v in r.items() if k not in ('need_scores', 'feas_scores')} for r in ipp_c])
write_csv('exp1_comparison.csv', cmp_rows)

# ===================================================================== ЕКСПЕРИМЕНТ 2. 27 доповнень профілю
prof = SUMMARY_V3['readiness_example']['profile']
unknown = [k for k, v in prof.items() if v is None]
assert unknown == ['H4', 'G1', 'G3'], unknown
FW = {c: Fraction(str(w)) for c, w in WEIGHTS.items()}


def kg_exact(sc):
    return sum(FW[c] * sum(Fraction(str(sc['%s%d' % (c, i)])) for i in range(1, 5)) / 4 for c in COMPONENTS)


def level_exact(x):
    if x <= Fraction(1, 4):
        return 'критичний'
    if x <= Fraction(1, 2):
        return 'базовий'
    if x <= Fraction(3, 4):
        return 'достатній'
    return 'високий'


TRAJ = {'критичний': 'підготовчі заходи без генеративних функцій',
        'базовий': 'пілот на одному-двох процесах',
        'достатній': 'розширення на пріоритетні процеси з інтелектуальним структуруванням',
        'високий': 'інтеграція в систему управління'}
enum = []
for vals in product((0, .5, 1), repeat=3):
    sc = dict(prof)
    sc.update(dict(zip(unknown, vals)))
    x = kg_exact(sc)
    assert abs(float(x) - kg({k: float(v) for k, v in sc.items()})[0]) < 1e-12
    lv = level_exact(x)
    closed = [g for g in ('G1', 'G3') if sc[g] == 0]
    dec_a = TRAJ[lv]
    if closed:
        dec_b = 'підготовчі заходи; генеративні функції не публікуються до виконання умов %s' % ', '.join(closed)
    else:
        dec_b = TRAJ[lv]
    enum.append({'H4': vals[0], 'G1': vals[1], 'G3': vals[2], 'kg_exact': str(x), 'kg': float(x), 'level': lv,
                 'gates_closed': ','.join(closed), 'gates_ok': not closed, 'decision_A': dec_a, 'decision_B': dec_b,
                 'differs': dec_a != dec_b})
kmin, kmax = min(e_['kg'] for e_ in enum), max(e_['kg'] for e_ in enum)
c_suff = sum(e_['level'] == 'достатній' for e_ in enum)
c_closed = sum(not e_['gates_ok'] for e_ in enum)
c_suff_closed = sum(e_['level'] == 'достатній' and not e_['gates_ok'] for e_ in enum)
c_differs = sum(e_['differs'] for e_ in enum)
b = kg_bounds(prof)
CONTROL2 = {'total': 27, 'min': 0.49375, 'max': 0.60625, 'sufficient': 26, 'closed': 15, 'sufficient_closed': 14}
got2 = {'total': len(enum), 'min': kmin, 'max': kmax, 'sufficient': c_suff, 'closed': c_closed,
        'sufficient_closed': c_suff_closed}
for k, v in CONTROL2.items():
    assert abs(got2[k] - v) < 1e-12, (k, got2[k], v)
assert abs(kmin - b['lower']) < 1e-12 and abs(kmax - b['upper']) < 1e-12, 'межі перебору = формула (3.1)'
levels_count = {}
for e_ in enum:
    levels_count[e_['level']] = levels_count.get(e_['level'], 0) + 1
R['experiment2'] = {'unknown': unknown, 'control': CONTROL2, 'result': got2, 'levels': levels_count,
                    'decisions_differ': c_differs, 'bounds_formula': [b['lower'], b['upper']],
                    'note': 'Частоти доповнень не є ймовірностями: розподіл невідомих показників не встановлено.'}
write_csv('exp2_enumeration.csv', enum)
L('Перебір: ', got2, 'рівні', levels_count, 'рішення А і Б різняться в', c_differs, 'доповненнях')

# ===================================================================== ЕКСПЕРИМЕНТ 3. Приріст цінності ШІ
X = {'Q': 400, 't0': 12, 't1': 7, 'C': 300, 'rho': 0.40, 'I0': 60000, 'O': 30000, 'r': 0.10, 'T': 5}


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
    """Мінімальне скорочення часу на запит (хв), за якого приріст NPV дорівнює нулю."""
    ramp = ramp or [1.0] * T
    a = sum(ramp[t - 1] * (1 + r) ** -t for t in range(1, T + 1))
    return 5 * (I0 + (O + extra) * annuity(r, T)) / (rho * C * Q * a)


base3 = ai_increment(X['Q'], X['t0'] - X['t1'], X['C'], X['rho'], X['I0'], X['O'], X['r'], X['T'])
dtm = dt_min(X['Q'], X['C'], X['rho'], X['I0'], X['O'], X['r'], X['T'])
CONTROL3 = {'H': 400, 'V': 120000, 'B': 48000, 'net': 18000, 'npv': 8234.16, 'dt_min': 4.7737}
assert abs(base3['H'] - 400) < 1e-9 and abs(base3['V'] - 120000) < 1e-6 and abs(base3['B'] - 48000) < 1e-6
assert abs(base3['net'] - 18000) < 1e-6 and abs(base3['npv'] - 8234.16) < 0.01 and abs(dtm - 4.7737) < 0.0001
assert abs(ai_increment(X['Q'], dtm, X['C'], X['rho'], X['I0'], X['O'], X['r'], X['T'])['npv']) < 1e-6
grid3 = []
for Q in (200, 400, 600, 800):
    for dt in (2, 4, 6, 8):
        for rho in (0.25, 0.40, 0.60):
            res = ai_increment(Q, dt, X['C'], rho, X['I0'], X['O'], X['r'], X['T'])
            grid3.append({'Q': Q, 'dt': dt, 'rho': rho, 'npv': res['npv'], 'positive': res['npv'] > 0})
n_pos = sum(g_['positive'] for g_ in grid3)
RAMP = [0.5, 1, 1, 1, 1]           # темп освоєння базового умовного сценарію розділу 3.3
ramp3 = ai_increment(X['Q'], X['t0'] - X['t1'], X['C'], X['rho'], X['I0'], X['O'], X['r'], X['T'], ramp=RAMP)
dtm_ramp = dt_min(X['Q'], X['C'], X['rho'], X['I0'], X['O'], X['r'], X['T'], ramp=RAMP)
VERIF = 50 * 300                   # додаткова перевірка проєктів, підготовлених моделлю: 50 год/рік за 300 грн/год (П)
verif3 = ai_increment(X['Q'], X['t0'] - X['t1'], X['C'], X['rho'], X['I0'], X['O'], X['r'], X['T'], extra=VERIF)
dtm_verif = dt_min(X['Q'], X['C'], X['rho'], X['I0'], X['O'], X['r'], X['T'], extra=VERIF)
# порогова умова через реалізований вивільнений час: rho * H >= (O + I0 / a_T) / C
REAL_H = (X['O'] + X['I0'] / annuity(X['r'], X['T'])) / X['C']
assert abs(REAL_H - X['rho'] * 12 * X['Q'] * dtm / 60) < 1e-9
R['experiment3_threshold_realised_hours'] = REAL_H
R['experiment3'] = {'inputs': X, 'control': CONTROL3, 'base': base3, 'dt_min': dtm, 'grid': grid3, 'grid_positive': n_pos,
                    'ramp': {'ramp': RAMP, 'result': ramp3, 'dt_min': dtm_ramp},
                    'verification_cost': {'extra_annual': VERIF, 'result': verif3, 'dt_min': dtm_verif},
                    'annuity_factor': annuity(X['r'], X['T'])}
write_csv('exp3_sensitivity.csv', grid3)
L('ШІ-приріст: база', base3, 'dt_min', dtm, '| додатних у сітці', n_pos, 'з', len(grid3))
L('  нарощування', ramp3, dtm_ramp, '| з додатковою перевіркою', verif3, dtm_verif)

# ===================================================================== тести
tests = 0
assert R['experiment1']['readiness']['level'] in ('достатній', 'високий'); tests += 1
assert abs(sum(WEIGHTS.values()) - 1) < 1e-12; tests += 1
assert all(0 <= p_['need'] <= 1 and 0 <= p_['feas'] <= 1 for p_ in ipp_c); tests += 1
assert all(k_['IKZ1_hi'] <= k_['IKZ0_hi'] + 1e-12 for k_ in know_c); tests += 1
assert all(k_['R0']['frechet_low'] - 1e-12 <= k_['R0']['common_event'] <= k_['R0']['frechet_high'] + 1e-12 for k_ in know_c); tests += 1
assert len(enum) == 27 and len({(e_['H4'], e_['G1'], e_['G3']) for e_ in enum}) == 27; tests += 1
assert c_differs == c_closed; tests += 1          # рішення різняться саме тоді, коли умова запуску не виконана
assert ramp3['npv'] < base3['npv'] and dtm_ramp > dtm; tests += 1
assert verif3['npv'] < base3['npv'] and dtm_verif > dtm; tests += 1
assert all((g_['npv'] > 0) == (g_['dt'] > dt_min(g_['Q'], X['C'], g_['rho'], X['I0'], X['O'], X['r'], X['T']))
           for g_ in grid3); tests += 1
R['tests_passed'] = tests
L('Тестів пройдено:', tests, '| контрольні значення експериментів 2 і 3 збігаються')
with open(os.path.join(OUT, 'results.json'), 'w', encoding='utf-8') as f:
    json.dump(R, f, ensure_ascii=False, indent=1)
with open(os.path.join(OUT, 'log.txt'), 'w', encoding='utf-8') as f:
    f.write('\n'.join(LOG) + '\n')
print('\n'.join(LOG))
