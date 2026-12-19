# -*- coding: utf-8 -*-
"""Моделі розділу 3 (лише стандартна бібліотека). Запуск: python3 -I.

Позначення типів даних (Р-26): О - офіційна статистика; РА - розрахунок автора;
П - сценарне припущення; І - ілюстративне значення. Жодне значення не є даними підприємства.
"""
from math import prod, isfinite
import random

# ------------------------------------------------------------------ 1. Готовність КГ_ШІ (2.3)
COMPONENTS = ['S', 'D', 'P', 'H', 'F', 'G']
WEIGHTS = {'S': 0.20, 'D': 0.20, 'P': 0.15, 'H': 0.15, 'F': 0.15, 'G': 0.15}
INDICATORS = {  # дослівно за табл. 2.30
    'S1': 'наявність бачення використання ШІ', 'S2': 'наявність пріоритетних напрямів використання ШІ',
    'S3': 'підтримка керівництва', 'S4': 'включення ШІ до цифрової або бізнес-стратегії',
    'D1': 'рівень структурованості даних', 'D2': 'інтегрованість ІТ-систем',
    'D3': 'наявність хмарної/обчислювальної інфраструктури', 'D4': 'наявність правил управління даними',
    'P1': 'рівень цифровізації основних процесів', 'P2': 'формалізованість робочих процесів',
    'P3': 'наявність аналітики в прийнятті рішень', 'P4': 'потенціал процесів до автоматизації',
    'H1': 'цифрова грамотність керівників', 'H2': 'наявність працівників із навичками використання ШІ',
    'H3': 'регулярність навчання персоналу', 'H4': 'готовність до організаційних змін',
    'F1': 'наявність бюджету на цифровізацію', 'F2': 'готовність фінансувати пілоти',
    'F3': 'доступ до зовнішніх сервісів/партнерів, які надають послуги ШІ',
    'F4': 'практика оцінки економічного ефекту',
    'G1': 'наявність політик безпеки даних', 'G2': 'наявність підходів до оцінювання ризиків штучного інтелекту',
    'G3': 'визначення відповідальності', 'G4': 'врахування етичних і правових аспектів',
}
ALLOWED = (0.0, 0.5, 1.0)

def components(scores):
    """scores: {'S1':0.5,...}; повертає середнє за кожною складовою. Пропуски не допускаються."""
    out = {}
    for c in COMPONENTS:
        vals = [scores['%s%d' % (c, i)] for i in range(1, 5)]
        for v in vals:
            if v not in ALLOWED:
                raise ValueError('Недопустиме значення показника: %r' % v)
        out[c] = sum(vals) / 4.0
    return out

def kg(scores, weights=WEIGHTS):
    comp = components(scores)
    return sum(weights[c] * comp[c] for c in COMPONENTS), comp

def level(x):
    """Р-11: [0;0,25] критичний; (0,25;0,50] базовий; (0,50;0,75] достатній; (0,75;1] високий.
    Класифікація до округлення."""
    if x < 0 or x > 1 + 1e-12:
        raise ValueError('КГ поза [0;1]')
    if x <= 0.25 + 1e-12:
        return 'критичний'
    if x <= 0.50 + 1e-12:
        return 'базовий'
    if x <= 0.75 + 1e-12:
        return 'достатній'
    return 'високий'

GATES = ['G1', 'G3']  # некомпенсаторні умови запуску генерованих процедур

def bottlenecks(comp, threshold=0.25):
    return [c for c in COMPONENTS if comp[c] <= threshold + 1e-12]

def gates_closed(scores):
    return [g for g in GATES if scores[g] == 0.0]

def kg_bounds(scores, weights=WEIGHTS):
    """Межі КГ_ШІ за неповної діагностики: невідомий показник (None) може набути будь-якого значення
    шкали {0; 0,5; 1}. K_L - усі невідомі 0, K_U - усі невідомі 1. Межі невизначеності, не довірчий
    інтервал. Стан умов запуску G1, G3: 'невідомо' / 'закрито' / 'попередньо відкрито'."""
    lo = hi = 0.0
    unknown = []
    for c in COMPONENTS:
        for i in range(1, 5):
            k = '%s%d' % (c, i)
            v = scores.get(k)
            if v is None:
                unknown.append(k)
                hi += weights[c] / 4.0
            else:
                if v not in ALLOWED:
                    raise ValueError('Недопустиме значення показника: %r' % v)
                lo += weights[c] * v / 4.0
                hi += weights[c] * v / 4.0
    gates = {g: ('невідомо' if scores.get(g) is None else 'закрито' if scores[g] == 0 else 'попередньо відкрито')
             for g in GATES}
    order = ['критичний', 'базовий', 'достатній', 'високий']
    i0, i1 = order.index(level(lo)), order.index(level(min(hi, 1.0)))
    return {'lower': lo, 'upper': hi, 'width': hi - lo, 'unknown': unknown, 'levels': order[i0:i1 + 1],
            'gates': gates}

def apply_rules(scores, rules):
    """rules: [(показник, зміна)], зміна в межах шкали {0;0,5;1}."""
    s = dict(scores)
    for ind, delta in rules:
        s[ind] = min(1.0, max(0.0, s[ind] + delta))
    return s

def weight_sensitivity(scores, n=10000, concentration=200.0, seed=20261210):
    """Невизначеність ваг: ваги з розподілу Діріхле з середнім, що дорівнює базовим вагам.
    Повертає частку випробувань, у яких рівень збігається з базовим, і діапазон КГ."""
    rnd = random.Random(seed)
    base_val, comp = kg(scores)
    base_lvl = level(base_val)
    same = 0
    lo, hi = 1.0, 0.0
    for _ in range(n):
        g = [rnd.gammavariate(concentration * WEIGHTS[c], 1.0) for c in COMPONENTS]
        s = sum(g)
        w = {c: g[i] / s for i, c in enumerate(COMPONENTS)}
        v = sum(w[c] * comp[c] for c in COMPONENTS)
        lo, hi = min(lo, v), max(hi, v)
        same += (level(v) == base_lvl)
    eq = sum(comp[c] for c in COMPONENTS) / 6.0
    return {'base': base_val, 'level': base_lvl, 'share_same_level': same / n, 'min': lo, 'max': hi,
            'equal_weights': eq, 'equal_level': level(eq)}

# ------------------------------------------------------------------ 2. Пріоритизація процесів (ІПП)
def anchor(b):
    if b not in (1, 2, 3, 4, 5):
        raise ValueError('Бал має бути цілим 1..5')
    return (b - 1) / 4.0

def ipp(scores, weights):
    """scores: {критерій: бал 1..5}; weights: {критерій: вага}, сума 1."""
    s = sum(weights.values())
    if abs(s - 1) > 1e-9:
        raise ValueError('Сума ваг не дорівнює 1')
    return sum(weights[k] * anchor(scores[k]) for k in weights)

def quadrant(need, feas, safety=False, cut=0.5):
    if safety:
        return 'обов’язковий захист'
    if need >= cut and feas >= cut:
        return 'першочерговий'
    if need >= cut:
        return 'підготовчий'
    if feas >= cut:
        return 'поточний'
    return 'відкладений'

def ipp_weight_robustness(processes, need_w, feas_w, n=5000, concentration=50.0, seed=20261210):
    """Частка випробувань із випадковими вагами (Діріхле навколо заданих), у яких процес
    потрапляє в той самий квадрант."""
    rnd = random.Random(seed)
    def draw(w):
        keys = list(w)
        g = [rnd.gammavariate(concentration * w[k], 1.0) for k in keys]
        s = sum(g)
        return {k: g[i] / s for i, k in enumerate(keys)}
    base = {p: quadrant(ipp(v['need'], need_w), ipp(v['feas'], feas_w), v.get('safety', False))
            for p, v in processes.items()}
    same = {p: 0 for p in processes}
    for _ in range(n):
        nw, fw = draw(need_w), draw(feas_w)
        for p, v in processes.items():
            q = quadrant(ipp(v['need'], nw), ipp(v['feas'], fw), v.get('safety', False))
            same[p] += (q == base[p])
    return {p: same[p] / n for p in processes}

# ------------------------------------------------------------------ 3. Критичність знань і ризик втрати
def loss_probability(qs, common=0.0):
    """Імовірність того, що протягом року знання стане недоступним через вибуття всіх носіїв.
    qs - безумовні (маргінальні) річні ймовірності вибуття носіїв (сценарні, не рівень плинності);
    common - імовірність pi спільної події C, за якої вибувають усі носії одночасно; поза C вибуття
    умовно незалежні з умовними ймовірностями u_i = (q_i - pi)/(1 - pi), що зберігає маргінальні q_i.
    Повертає: незалежність, нижня і верхня межі Фреше за невідомої залежності, сценарій спільної події
    P = pi + (1 - pi)·prod(u_i). Допустимо 0 <= pi <= min(q_i); pi = 1 лише якщо всі q_i = 1 (тоді P = 1).
    n = 0 обробляється окремо як наявний дефіцит."""
    n = len(qs)
    if n == 0:
        raise ValueError('n = 0: знання вже не має носія (наявний дефіцит), імовірність не обчислюється')
    for q in qs:
        if not (isfinite(q) and 0 <= q <= 1):
            raise ValueError('q поза [0;1]')
    if not (isfinite(common) and 0 <= common <= min(qs) + 1e-15):
        raise ValueError('pi має належати [0; min(q_i)]: спільна подія не може бути ймовірнішою за вибуття окремого носія')
    ind = prod(qs)
    lo = max(0.0, sum(qs) - n + 1)
    hi = min(qs)
    if common >= 1:
        ce = 1.0
    else:
        u = [(q - common) / (1 - common) for q in qs]
        ce = common + (1 - common) * prod(u)
    assert lo - 1e-12 <= ce <= hi + 1e-12, 'спільна подія поза межами Фреше'
    return {'independent': ind, 'frechet_low': lo, 'frechet_high': hi, 'common_event': ce}

def protected_share(coverage, access):
    """Ефективно захищена частка змісту знання: зафіксована у верифікованій процедурі (c)
    і доступна в точці виконання роботи (a)."""
    for v in (coverage, access):
        if not 0 <= v <= 1:
            raise ValueError('частка поза [0;1]')
    return coverage * access

def loss_risk(qs, coverage, access, common=0.0):
    """R = (1 - c·a)·P: очікувана частка змісту знання, яка стане недоступною протягом року.
    Для n = 0 повертає (1 - c·a) як наявний дефіцит (P = 1)."""
    e = protected_share(coverage, access)
    if len(qs) == 0:
        return {'deficit': True, 'independent': 1 - e, 'frechet_low': 1 - e, 'frechet_high': 1 - e,
                'common_event': 1 - e, 'e': e}
    p = loss_probability(qs, common)
    r = {k: (1 - e) * v for k, v in p.items()}
    r['deficit'] = False
    r['e'] = e
    return r

def significance(consequence, restore_time, tacitness):
    """Вагомість знання V: середнє трьох нормованих ознак (бали 1..5)."""
    return (anchor(consequence) + anchor(restore_time) + anchor(tacitness)) / 3.0

# ------------------------------------------------------------------ 4. Результативність (ІРТ)
def progress(b, a, t, direction=+1):
    """z = (a - b)/(t - b) без обрізання. direction: +1 (більше краще) або -1 (менше краще)
    перевіряє узгодженість цілі з напрямом. Повертає dict зі статусом."""
    if a is None or b is None or t is None:
        return {'z': None, 'r': None, 'status': 'NA'}
    if (t - b) * direction < 0:
        raise ValueError('Ціль суперечить напряму показника')
    if t == b:
        ok = (a - t) * direction >= 0
        return {'z': None, 'r': 1.0 if ok else 0.0, 'status': 'утримання' if ok else 'погіршення'}
    z = (a - b) / (t - b)
    r = min(1.0, max(0.0, z))
    status = 'погіршення' if z < 0 else ('перевиконання' if z > 1 else 'в межах цілі')
    return {'z': z, 'r': r, 'status': status}

def group_index(results, min_share=2 / 3):
    vals = [x['r'] for x in results if x['r'] is not None]
    if len(results) == 0 or len(vals) / len(results) < min_share - 1e-12:
        return None
    return sum(vals) / len(vals)

def irt(groups, weights=None):
    """groups: {група: індекс або None}. Якщо будь-яка група NA - ІРТ не обчислюється."""
    keys = list(groups)
    if any(groups[k] is None for k in keys):
        return None
    weights = weights or {k: 1.0 / len(keys) for k in keys}
    return sum(weights[k] * groups[k] for k in keys)

def group_bounds(results):
    """Межі групового індексу за повним набором показників: відсутнє r (None) замінюється 0 (нижня межа)
    або 1 (верхня межа). Не скасовує правила мінімальної повноти і статусів погіршення."""
    n = len(results)
    known = [x['r'] for x in results if x['r'] is not None]
    miss = n - len(known)
    return (sum(known) / n, (sum(known) + miss) / n)

def irt_bounds(group_results, weights=None):
    """group_results: {група: [результати progress()]}; повертає межі груп і ІРТ (ті самі ваги)."""
    keys = list(group_results)
    weights = weights or {k: 1.0 / len(keys) for k in keys}
    gb = {k: group_bounds(v) for k, v in group_results.items()}
    lo = sum(weights[k] * gb[k][0] for k in keys)
    hi = sum(weights[k] * gb[k][1] for k in keys)
    return gb, (lo, hi)

def irt_level(x):
    if x is None:
        return 'не визначено'
    if x <= 0.25 + 1e-12:
        return 'ефект не підтверджено'
    if x <= 0.50 + 1e-12:
        return 'частковий результат'
    if x <= 0.75 + 1e-12:
        return 'суттєвий результат'
    return 'цільовий результат'

# ------------------------------------------------------------------ 5. Економіка
def npv(flows, rate):
    check_rate(rate)
    return sum(f / (1 + rate) ** t for t, f in enumerate(flows))

def check_rate(rate):
    if not (isfinite(rate) and rate > -1):
        raise ValueError('ставка дисконтування має бути скінченною і більшою за -1')

def check_share(name, x):
    if not (isfinite(x) and 0 <= x <= 1):
        raise ValueError('%s має належати [0;1]' % name)

def payback_info(flows, rate):
    """Дисконтований строк окупності (3.25): t - 1 + (-CD_{t-1}) / DCF_t для першого переходу накопиченого
    дисконтованого потоку CD від від'ємного до невід'ємного значення. Якщо CD_0 >= 0 (немає початкових
    витрат), строк дорівнює 0 (окремий випадок). 'stable' = False, якщо після першого переходу CD знову
    стає від'ємним (перша, а не стійка окупність). first = None, якщо в межах горизонту не досягнуто."""
    check_rate(rate)
    cum = []
    c = 0.0
    for t, f in enumerate(flows):
        c += f / (1 + rate) ** t
        cum.append(c)
    if cum[0] >= 0:
        first = 0.0
        k = 0
    else:
        first = None
        k = None
        for t in range(1, len(flows)):
            if cum[t] >= 0 > cum[t - 1]:
                d = flows[t] / (1 + rate) ** t
                first = t - 1 + (-cum[t - 1]) / d
                k = t
                break
    stable = None if k is None else all(x >= 0 for x in cum[k:])
    return {'first': first, 'stable': stable}

def discounted_payback(flows, rate):
    """Дисконтований строк окупності першого переходу (див. payback_info); None, якщо не досягнуто."""
    return payback_info(flows, rate)['first']

def roi(npv_value, pv_cost):
    """Рентабельність = NPV / PV витрат; не визначена (None), якщо PV витрат дорівнює нулю."""
    if pv_cost == 0:
        return None
    return npv_value / pv_cost

def cumulative_discounted(flows, rate):
    out = []
    c = 0.0
    for t, f in enumerate(flows):
        c += f / (1 + rate) ** t
        out.append(c)
    return out

def bisect_zero(fun, lo, hi, tol=1e-7, it=200):
    flo, fhi = fun(lo), fun(hi)
    if flo == 0:
        return lo
    if fhi == 0:
        return hi
    if flo * fhi > 0:
        return None
    for _ in range(it):
        mid = (lo + hi) / 2
        fm = fun(mid)
        if abs(fm) < tol or hi - lo < tol:
            return mid
        if flo * fm < 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2
