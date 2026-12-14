# -*- coding: utf-8 -*-
"""Тести моделей розділу 3. Запуск: python3 -I management_models/test_kg_models.py"""
import os
import sys
from itertools import product
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kg_models import *  # noqa

fails = 0
def check(cond, msg):
    global fails
    if not cond:
        fails += 1
        print('FAIL:', msg)

# 1. Інтервали рівнів: кожне досяжне значення КГ має рівень; межі включаються праворуч
vals = set()
for comb in product([0, 1, 2, 3, 4, 5, 6, 7, 8], repeat=6):
    v = sum(WEIGHTS[c] * comb[i] / 8 for i, c in enumerate(COMPONENTS))
    vals.add(round(v, 10))
check(len(vals) == 155, 'кількість досяжних значень КГ = 155, отримано %d' % len(vals))
for v in vals:
    level(v)
check(level(0.25) == 'критичний' and level(0.25625) == 'базовий', 'межа 0,25')
check(level(0.5) == 'базовий' and level(0.50625) == 'достатній', 'межа 0,50')
check(level(0.75) == 'достатній' and level(0.75625) == 'високий', 'межа 0,75')

# 2. Недопустимі бали і пропуски
try:
    components({k: 0.3 for k in INDICATORS})
    check(False, 'бал 0,3 мав бути відхилений')
except ValueError:
    pass

# 3. Імовірність втрати: незалежність, межі Фреше, спільна подія, n = 0
p = loss_probability([0.3, 0.25])
check(abs(p['independent'] - 0.075) < 1e-12, 'добуток')
check(p['frechet_low'] == 0.0 and abs(p['frechet_high'] - 0.25) < 1e-12, 'межі Фреше')
check(p['frechet_low'] <= p['independent'] <= p['frechet_high'], 'незалежність у межах')
check(abs(loss_probability([0.9, 0.8])['frechet_low'] - 0.7) < 1e-12, 'нижня межа 0,7')
check(abs(loss_probability([0.2], common=0.1)['common_event'] - 0.2) < 1e-12, 'спільна подія зберігає маргінальну q (n=1)')
# v3: виправлена формула спільної події (3.8): P = pi + (1-pi)·prod((q_i-pi)/(1-pi))
check(abs(loss_probability([.25], .05)['common_event'] - .25) < 1e-12, 'q=[.25], pi=.05 -> .25')
check(abs(loss_probability([.2, .25, .3], 0.0)['common_event'] - .015) < 1e-12, 'pi=0 -> добуток')
_q = [.2, .25, .3]
_u = [(x - .05) / .95 for x in _q]
check(abs(loss_probability(_q, .05)['common_event'] - (.05 + .95 * _u[0] * _u[1] * _u[2])) < 1e-12, 'неоднакові q')
check(abs(loss_probability(_q, .2)['common_event'] - .2) < 1e-12, 'pi = min(q) -> pi')
for _bad in (-.01, .21, float('nan')):
    try:
        loss_probability(_q, _bad)
        check(False, 'помилкове pi %r мало бути відхилене' % _bad)
    except ValueError:
        pass
check(loss_probability([1.0, 1.0], 1.0)['common_event'] == 1.0, 'усі q=1, pi=1 -> 1')
for _qs in ([.3], [.1, .9], [.2, .25, .3], [.5, .5, .5, .5], [.15, .2]):
    for _k in range(0, 11):
        _pi = min(_qs) * _k / 10
        _p = loss_probability(_qs, _pi)
        check(_p['frechet_low'] - 1e-12 <= _p['common_event'] <= _p['frechet_high'] + 1e-12,
              'спільна подія в межах Фреше %r %r' % (_qs, _pi))
        check(_p['common_event'] >= _p['independent'] - 1e-12, 'спільна подія не менша за незалежність')
try:
    loss_probability([])
    check(False, 'n=0 мало бути відхилене')
except ValueError:
    pass
r = loss_risk([], 0.2, 0.5)
check(r['deficit'] and abs(r['independent'] - 0.9) < 1e-12, 'n=0 як дефіцит')
check(abs(loss_risk([0.5], 1.0, 1.0)['independent']) < 1e-12, 'повністю захищене знання')

# 4. Прогрес без обрізання
check(abs(progress(10, 12, 5, -1)['z'] + 0.4) < 1e-12 and progress(10, 12, 5, -1)['status'] == 'погіршення', 'погіршення')
check(abs(progress(10, 3, 5, -1)['z'] - 1.4) < 1e-12 and progress(10, 3, 5, -1)['r'] == 1.0, 'перевиконання')
check(progress(None, 3, 5)['status'] == 'NA', 'NA')
check(progress(5, 5, 5, +1)['status'] == 'утримання', 'утримання при b=t')
check(progress(100, 104, 100, -1)['status'] == 'погіршення', 'утримання не досягнуто')
try:
    progress(10, 8, 12, -1)
    check(False, 'суперечлива ціль')
except ValueError:
    pass
check(group_index([{'r': 1}, {'r': None}, {'r': None}]) is None, 'менше 2/3 даних')
check(irt({'a': 0.5, 'b': None}) is None, 'ІРТ не визначається з NA групою')

# 4a. v3: межі за неповних даних
_full = {k: .5 for k in INDICATORS}
_b = kg_bounds(_full)
check(abs(_b['lower'] - _b['upper']) < 1e-12 and abs(_b['lower'] - kg(_full)[0]) < 1e-12, 'повний профіль: межі збігаються з КГ')
_part = dict(_full); _part['H4'] = None; _part['G1'] = None; _part['G3'] = None
_b = kg_bounds(_part)
check(abs(_b['width'] - (.15 / 4 * 3)) < 1e-12, 'ширина інтервалу 3 невідомих (ваги 0,15)')
check(_b['gates']['G1'] == 'невідомо' and _b['gates']['G3'] == 'невідомо', 'невідомі умови запуску')
_e = kg_bounds({})
check(_e['lower'] == 0 and abs(_e['upper'] - 1) < 1e-12 and len(_e['levels']) == 4, 'порожня анкета: [0;1]')
_gb, (_lo, _hi) = irt_bounds({'a': [{'r': .5}, {'r': None}], 'b': [{'r': 1.0}]})
check(abs(_gb['a'][0] - .25) < 1e-12 and abs(_gb['a'][1] - .75) < 1e-12, 'межі групи з пропуском')
check(abs(_lo - .625) < 1e-12 and abs(_hi - .875) < 1e-12, 'межі ІРТ')

# 5. Економіка
check(abs(npv([-100, 0, 0], 0.1) + 100) < 1e-12, 'NPV нульових вигід')
check(abs(npv([-100, 110], 0.1)) < 1e-9, 'NPV = 0')
check(discounted_payback([-100, 50, 50], 0.0) == 2.0, 'окупність 2')
check(discounted_payback([-100, 10, 10], 0.1) is None, 'окупність не досягнута')
check(abs(bisect_zero(lambda x: x - 0.3, 0, 1) - 0.3) < 1e-6, 'пошук граничного значення')
check(bisect_zero(lambda x: x + 1, 0, 1) is None, 'кореня немає на [0;1]')
# v3: окупність - перший перехід, стійкість, нульові початкові витрати; ROI; ставка
check(payback_info([0, 10, 10], 0.1)['first'] == 0.0, 'нульові початкові витрати -> 0')
_pi = payback_info([-100, 120, -50], 0.0)
check(abs(_pi['first'] - 100 / 120) < 1e-12 and _pi['stable'] is False, 'перша, не стійка окупність')
check(payback_info([-100, 60, 60], 0.0)['stable'] is True, 'стійка окупність')
_f = [-100, 40, 50, 60]
_cd = cumulative_discounted(_f, .1)
_t = next(t for t in range(1, 4) if _cd[t] >= 0 > _cd[t - 1])
check(abs(discounted_payback(_f, .1) - (_t - 1 + (-_cd[_t - 1]) / (_f[_t] / 1.1 ** _t))) < 1e-12, 'формула (3.25)')
check(roi(10.0, 0.0) is None and abs(roi(10.0, 50.0) - .2) < 1e-12, 'ROI не визначена за нульових витрат')
for _bad in (-1.0, float('inf')):
    try:
        npv([-1, 1], _bad)
        check(False, 'ставка %r мала бути відхилена' % _bad)
    except ValueError:
        pass

# 6. ІПП
check(abs(ipp({'a': 5, 'b': 1}, {'a': .5, 'b': .5}) - 0.5) < 1e-12, 'ІПП')
check(quadrant(0.8, 0.2) == 'підготовчий' and quadrant(0.2, 0.8) == 'поточний', 'квадранти')
check(quadrant(0.1, 0.1, True) == 'обов’язковий захист', 'вимога безпеки')

print('Тестів з помилками:', fails)
sys.exit(1 if fails else 0)
