# -*- coding: utf-8 -*-
"""Розділ "Управлінська аналітика" (версія 1.1): показники методики розділу 3 дисертації в інтерфейсі.

Усі розрахунки - kg.methodology.scenarios (перевірено регресійними тестами проти реєстрів чисел). Користувач може
змінювати вхідні припущення в межах сеансу; збережені в базі значення і результати дисертації не змінюються.
Значення умовних підприємств - ілюстративні або сценарні, не дані реального підприємства.
"""
from __future__ import annotations

import math
import os
from decimal import ROUND_HALF_UP, Decimal

import altair as alt
import pandas as pd
import streamlit as st

import kg_style as UI
from kg import analytics_state as AS
from kg.management import portfolio_from_inventory
from kg.methodology import scenarios as S
from kg.roles import PermissionDenied

TABS = {"overview": "Огляд", "knowledge": "Критичні знання", "processes": "Процеси", "portfolio": "Заходи збереження",
        "effectiveness": "Результативність", "economics": "Економіка", "decision": "Рішення"}
NOTE = ("Ілюстративні і сценарні значення умовного металообробного підприємства Б (розділ 3 дисертації). "
        "Це не виміряні дані підприємства; змінені тут припущення діють лише в цьому сеансі.")
QUAD_ORDER = ["обов’язковий захист", "першочерговий", "підготовчий", "поточний", "відкладений"]


def _half_up(x, nd):
    q = Decimal(1).scaleb(-nd)
    return Decimal(repr(round(x, 9))).quantize(q, rounding=ROUND_HALF_UP)   # без шуму подання дробів


def _shown(x):
    return x is not None and not isinstance(x, bool) and math.isfinite(x)


def pc(x, nd=1):
    """Відсотки з одним знаком, округлення "половина вгору", як у дисертації. Лише для показу."""
    if not _shown(x):
        return "-"
    return f"{_half_up(x * 100, nd):.{nd}f}".replace(".", ",")


def num(x, nd=1):
    """Число для показу (округлення лише тут; розрахунки і рішення використовують неокруглені значення)."""
    if not _shown(x):
        return "-"
    return f"{_half_up(x, nd):,.{nd}f}".replace(",", " ").replace(".", ",")


def k1(x):
    return num(x / 1000, 1) if _shown(x) else "-"


# ------------------------------------------------------------------ збереження введених значень між вкладками
STORE = "kg_an_store"


def _store() -> dict:
    """Постійне сховище введених припущень сеансу. Streamlit видаляє стан віджетів, яких немає на поточній вкладці,
    тому значення зберігаються тут і відновлюються при поверненні на вкладку."""
    return st.session_state.setdefault(STORE, {})


def pw(widget, key, default, *args, lo=None, hi=None, **kw):
    k = AS.PREFIX + key
    store = _store()
    if k not in st.session_state:
        st.session_state[k] = store.get(k, default)
    if lo is not None and st.session_state[k] is not None:
        st.session_state[k] = min(max(st.session_state[k], lo), hi)
    val = widget(*args, key=k, **kw)
    store[k] = val
    return val


def _reset_cb(prefix):
    AS.reset(_store(), prefix)
    for k in [k for k in st.session_state if str(k).startswith(AS.PREFIX + prefix)]:
        del st.session_state[k]


def reset_button(label, prefix, key):
    st.button(label, on_click=_reset_cb, args=(prefix,), key=f"reset_{key}")


def note():
    st.markdown(f'<div class="kg-note">{NOTE}</div>', unsafe_allow_html=True)


def reference_inventory():
    """Еталонний приклад розділу 3 (якщо в базі немає таблиць версії 1.1)."""
    rows = S.knowledge_table()
    out = []
    for i, (r, src) in enumerate(zip(rows, S.KOBJ), 1):
        out.append({"knowledge_id": f"З{i}", "title": r["object"].split(" ", 1)[1], "process_id": "", "calc": r,
                    "active_holders": r["n"], "holders": [{"holder_name": f"носій {j + 1}", "departure_q": q, "active": True}
                                                          for j, q in enumerate(r["qs"])],
                    "verified": False, "records": [], "safety": r["safety"], "measure_hours": S.PORTFOLIO_HOURS.get(i),
                    "measure_text": None, "data_kind": "І"})
    return out


def inventory(kg, uid, managed):
    """(перелік, з бази?, пояснення). Якщо в базі немає критичних знань, показують еталонний приклад розділу 3
    і прямо про це повідомляють."""
    if managed:
        inv = kg.knowledge_inventory(uid)
        if inv:
            return inv, True, None
        return reference_inventory(), False, ("У базі ще немає критичних знань. Нижче показано еталонний ілюстративний "
                                              "приклад розділу 3 дисертації, а не дані цієї бази.")
    return reference_inventory(), False, None


def render(kg, me, uid, tab, managed, link):
    if me["role"] not in ("manager", "coordinator"):
        st.info("Управлінська аналітика доступна керівнику і координатору знань.")
        return
    try:
        kg._require(uid, "view_dashboard")
    except PermissionDenied as e:
        st.error(f"Дію заблоковано правилами механізму: {UI.explain(e)}")
        return
    keys = list(TABS)
    cur = tab if tab in TABS else "overview"
    t = st.segmented_control("Розділ аналітики", keys, default=cur, format_func=TABS.get, label_visibility="collapsed",
                             key=f"seg_analytics_{tab or 'default'}") or cur
    note()
    inv, from_db, why = inventory(kg, uid, managed)
    if why:
        st.info(why)
    {"overview": overview, "knowledge": knowledge, "processes": processes, "portfolio": portfolio,
     "effectiveness": effectiveness, "economics": economics, "decision": decision}[t](kg, uid, inv, from_db, managed, link)


# ------------------------------------------------------------------ огляд
def overview(kg, uid, inv, from_db, managed, link):
    single = sum(1 for k in inv if k["active_holders"] == 1)
    deficit = sum(1 for k in inv if k["calc"]["deficit"])
    verified = sum(1 for k in inv if k["verified"])
    covered = [k for k in inv if not k["calc"]["deficit"]]
    top = max(covered, key=lambda k: k["calc"]["IKZ0_hi"]) if covered else None
    c = st.columns(5)
    c[0].metric("Критичних знань", len(inv))
    c[1].metric("З одним носієм", single)
    c[2].metric("Без носія (дефіцит)", deficit)
    c[3].metric("Перевірено і затверджено", verified)
    c[4].metric("Найбільша критичність", pc(top["calc"]["IKZ0_hi"]) + " %" if top else "-",
                help="ІКЗ за верхньою межею ймовірності вибуття; знання без активного носія сюди не входять (це дефіцит)")
    if not inv:
        st.info("Критичних знань не внесено.")
        return
    if not covered:
        st.warning("Жодне критичне знання не має активного носія: усі знання - наявний дефіцит. Збереження неможливе, "
                   "потрібне відновлення компетенції окремими рішеннями керівника.")
    st.caption("\"Перевірено і затверджено\" означає, що для знання є чинний запис після фахової перевірки і затвердження. "
               "Це не кількісне зниження ризику: показники ризику змінюються лише тоді, коли керівник оновлює оцінку "
               "зафіксованої частки і доступності знання.")
    if managed:
        s = kg.management_summary(uid)
        c2 = st.columns(3)
        c2[0].metric("Очікують власника процесу", s["owner_pending"])
        c2[1].metric("Потребують перегляду", s["overdue_reviews"])
        e = S.effectiveness()
        c2[2].metric("Результативність пілоту (ІРТ)", pc(e["irt"]) + " %", help="Ілюстративний пілот умовного підприємства Б")
    # результати трансформації за поточними припущеннями сеансу (ті самі розрахунки, що й у вкладках)
    st.markdown(UI.section("Результати трансформації · ілюстративний пілот умовного підприємства Б"), unsafe_allow_html=True)
    demo = os.environ.get("KG_DEFENCE") == "1"
    gates = AS.GATES.get(_store().get(AS.PREFIX + "dec_gates", "виконано" if demo else "невідомо"))
    dr = AS.decision_inputs(_store(), gates)
    c3 = st.columns(4)
    c3[0].metric("Фінансова NPV пілоту, тис. грн", k1(dr["values"]["npv_fin"]))
    c3[1].metric("Економічна NPV пілоту, тис. грн", k1(dr["values"]["npv_eco"]))
    c3[2].metric("Неусунені погіршення", len(dr["deterioration_list"]))
    c3[3].metric("Крок правил рішення", str(dr["step"]), help=S.DECISION_RULES[dr["step"]][1])
    st.caption(f"Крок {dr['step']}: {S.DECISION_RULES[dr['step']][1]}. Сценарій \"{dr['scenario']}\"; "
               + ("умови запуску - ілюстративне припущення демонстрації." if demo and gates else
                  "умови запуску не підтверджено - крок 1." if gates is not True else "умови запуску підтверджено.")
               + " Детальніше - вкладки \"Результативність\", \"Економіка\", \"Рішення\".")
    st.markdown(UI.section("Ризик утрати критичних знань"), unsafe_allow_html=True)
    rows = sorted(inv, key=lambda k: -(k["calc"]["IKZ0"]))
    st.markdown(UI.bars([{"label": k["title"], "value": k["calc"]["IKZ0"] * 100, "marker": k["calc"]["IKZ0_hi"] * 100,
                          "text": (f'дефіцит {pc(k["calc"]["IKZ0"])} %' if k["calc"]["deficit"] else
                                   f'{pc(k["calc"]["IKZ0"])} % · межа {pc(k["calc"]["IKZ0_hi"])} %'),
                          "color": "#94A3B8" if k["calc"]["deficit"] else (UI.NAVY if k["active_holders"] == 1 else "#A9B8C9")}
                         for k in rows], max([k["calc"]["IKZ0_hi"] * 100 for k in rows] + [1]),
                        legend=[("c", "без носія (дефіцит)", "#94A3B8"), ("c", "один носій", UI.NAVY),
                                ("c", "кілька носіїв", "#A9B8C9"), ("marker", "верхня межа Фреше", UI.INK)]),
                unsafe_allow_html=True)
    st.caption("Смуга - індекс критичності знання за незалежного вибуття носіїв, риска - за верхньою межею Фреше. Знання "
               "без носія - наявний дефіцит (сіра смуга: незахищена частка).")
    st.markdown(UI.table(["знання", "носіїв", "ризик утрати, %", "ІКЗ, %", "перевірене"],
                         [[k["title"], k["active_holders"],
                           "дефіцит " + pc(k["calc"]["R0"]["independent"]) if k["calc"]["deficit"] else
                           f'{pc(k["calc"]["R0"]["independent"])} / {pc(k["calc"]["R0"]["frechet_high"])}',
                           pc(k["calc"]["IKZ0"]), "так" if k["verified"] else "ні"] for k in rows], numeric=(1, 2, 3)),
                unsafe_allow_html=True)
    st.caption("Ризик утрати: за незалежного вибуття носіїв / за верхньою межею Фреше (невідомий зв’язок між звільненнями). "
               "Знання без носія - наявний дефіцит: показано незахищену частку.")
    l, r = st.columns(2)
    with l:
        st.markdown("**Концентрація знань у носіїв**")
        conc = {}
        for k in inv:
            for h in k["holders"]:
                if h.get("active", True):
                    conc.setdefault(h["holder_name"], []).append(k["title"])
        conc_rows = sorted(conc.items(), key=lambda x: -len(x[1]))
        if conc_rows:
            st.markdown(UI.bars([{"label": n, "value": len(v), "text": f"{len(v)} знань" if len(v) >= 5 else f"{len(v)} знання",
                                  "sub": "; ".join(v)} for n, v in conc_rows],
                                max(len(v) for _, v in conc_rows)), unsafe_allow_html=True)
        else:
            st.info("Активних носіїв критичних знань немає.")
    with r:
        st.markdown("**Рекомендований портфель заходів (фонд 40 год)**")
        pf = portfolio_calc(kg, uid, inv, from_db, managed, 40)
        if pf.get("blocked_mandatory"):
            st.warning("Портфель не сформовано: обов’язковий захід щодо знання, пов’язаного з безпекою, має неповні дані.")
        elif pf["best"] is None:
            st.warning("Допустимого портфеля немає: обов’язкові заходи щодо знань, пов’язаних з безпекою, не вміщуються "
                       "у фонд 40 год.")
        elif not pf["eligible"]:
            st.info("Немає знань з активними носіями і визначеним заходом збереження.")
        elif pf["best"]:
            st.markdown(UI.table(["захід", "год"], [[k.get("measure_text") or k["title"], num(k["measure_hours"], 0)]
                                                     for k in pf["selected"]], numeric=(1,)), unsafe_allow_html=True)
            st.caption(f"Сумарне зниження індексу критичності за верхньою межею: {num(pf['best']['effect'] * 100)} в. п.")
        for k in pf["deficits"]:
            st.caption(f"Знання без носія \"{k['title']}\": потрібне відновлення компетенції окремим рішенням керівника.")
    if managed:
        st.markdown("**Стан записів за етапами життєвого циклу**")
        counts = {}
        for row in kg.conn.execute("SELECT record_id FROM records"):
            lc = kg.lifecycle(row["record_id"])
            counts[lc["stage_label"]] = counts.get(lc["stage_label"], 0) + 1
        st.markdown(UI.table(["етап", "записів"], [[f"{n}. {lab}", counts.get(lab, 0)] for n, lab in
                                                   __import__("kg.management", fromlist=["LIFECYCLE"]).LIFECYCLE],
                             numeric=(1,)), unsafe_allow_html=True)


# ------------------------------------------------------------------ критичні знання і калькулятор
def knowledge(kg, uid, inv, from_db, managed, link):
    st.markdown("Індекс критичності знання ІКЗ = V · (1 − c · a) · P (формули (2)-(4) статті 2): вагомість V, "
                "зафіксована частка c, доступність на робочому місці a, імовірність утрати всіх носіїв P.")
    if not inv:
        st.info("Критичних знань не внесено.")
        return
    st.markdown(UI.table(
        ["знання", "носіїв", "вагомість V, %", "захищена частка до → ціль, %", "P незалежне / верхня межа, %",
         "ІКЗ до → після, %", "безпека", "тип даних"],
        [[k["title"], k["active_holders"], pc(k["calc"]["V"]),
          f'{pc(k["calc"]["e0"])} → ' + ("ціль задано не повністю" if k.get("target_status") == "partial" else
                                         "ціль не задано" if k.get("target_missing") else
                                         pc(k["calc"]["e1"]) + (" (нижча за поточну)" if k.get("target_below") else "")),
          "-" if k["calc"]["deficit"] else
          f'{pc(S.loss_probability(k["calc"]["qs"])["independent"])} / {pc(min(k["calc"]["qs"]))}',
          f'{pc(k["calc"]["IKZ0"])} → {pc(k["calc"]["IKZ1"])}', "так" if k["safety"] else "", k.get("data_kind", "І")]
         for k in inv], numeric=(1, 2)), unsafe_allow_html=True)
    if any(k.get("target_missing") for k in inv):
        st.caption("Для знань без повної цільової оцінки (не задано обох цільових величин) ціль прирівнюється до "
                   "поточного стану: ефект заходу не припускається, а захід не бере участі в оптимізації портфеля.")
    st.markdown("#### Калькулятор для одного знання")
    st.caption("Змінені тут значення діють лише в калькуляторі цього сеансу і не змінюють бази.")
    ids = [k["knowledge_id"] for k in inv]
    if st.session_state.get(AS.PREFIX + "kn_sel", ids[0]) not in ids or _store().get(AS.PREFIX + "kn_sel", ids[0]) not in ids:
        st.session_state.pop(AS.PREFIX + "kn_sel", None)
        _store().pop(AS.PREFIX + "kn_sel", None)
    kid = pw(st.selectbox, "kn_sel", ids[0], "Знання", ids,
             format_func=lambda x: next(k["title"] for k in inv if k["knowledge_id"] == x))
    if kid not in ids:
        kid = ids[0]
    k = next(x for x in inv if x["knowledge_id"] == kid)
    cols = st.columns(3)
    sc = (pw(cols[0].slider, f"kn_{kid}_cons", _score(kg, k, "consequence", 0), "Наслідки недоступності, бал", 1, 5),
          pw(cols[1].slider, f"kn_{kid}_rest", _score(kg, k, "restore_time", 1), "Час відновлення компетенції, бал", 1, 5),
          pw(cols[2].slider, f"kn_{kid}_tac", _score(kg, k, "tacitness", 2), "Ступінь неявності, бал", 1, 5))
    hold = [h for h in k["holders"] if h.get("active", True)]
    if not hold:
        st.info("Активних носіїв немає: знання - наявний дефіцит, імовірність утрати не обчислюється.")
    qs = [pw(st.slider, f"kn_{kid}_q{i}", float(h["departure_q"]), f"Річна сценарна ймовірність вибуття: {h['holder_name']}",
             0.0, 1.0, step=0.05) for i, h in enumerate(hold)]
    cv = _cov(kg, k)
    c2 = st.columns(4)
    c0 = pw(c2[0].slider, f"kn_{kid}_c0", float(cv[0]), "Зафіксована частка c до", 0.0, 1.0, step=0.05)
    a0 = pw(c2[1].slider, f"kn_{kid}_a0", float(cv[1]), "Доступність a до", 0.0, 1.0, step=0.05)
    c1 = pw(c2[2].slider, f"kn_{kid}_c1", float(cv[2]), "Ціль c після заходів", 0.0, 1.0, step=0.05)
    a1 = pw(c2[3].slider, f"kn_{kid}_a1", float(cv[3]), "Ціль a після заходів", 0.0, 1.0, step=0.05)
    common = 0.0
    if qs and min(qs) > 0:
        common = pw(st.slider, f"kn_{kid}_common", float(min(S.COMMON, min(qs))),
                    "Імовірність спільної події (усі носії вибувають разом)", 0.0, float(min(qs)), step=0.01,
                    lo=0.0, hi=float(min(qs)))
    elif qs:
        st.caption("Імовірність вибуття хоча б одного носія дорівнює нулю, тому спільна подія неможлива (0).")
    reset_button("Відновити вихідні значення калькулятора", f"kn_{kid}_", f"kn_{kid}")
    try:
        r = S.knowledge_row(k["title"], sc, qs, c0, a0, c1, a1, k["safety"], common)
        m = st.columns(4)
        m[0].metric("Вагомість V", pc(r["V"]) + " %")
        if r["deficit"]:
            m[1].metric("Наявний дефіцит", pc(r["R0"]["independent"]) + " %")
        else:
            p = S.loss_probability(qs, common)
            m[1].metric("P: межі Фреше", f'{pc(p["frechet_low"])}-{pc(p["frechet_high"])} %',
                        help=f'незалежне вибуття {pc(p["independent"])} %, спільна подія {pc(p["common_event"])} %')
        m[2].metric("ІКЗ до заходів", pc(r["IKZ0"]) + " %", help=f'верхня межа {pc(r["IKZ0_hi"])} %')
        m[3].metric("ІКЗ після заходів", pc(r["IKZ1"]) + " %", help=f'верхня межа {pc(r["IKZ1_hi"])} %')
    except ValueError as e:
        st.error(f"Некоректні вхідні значення: {e}")


def _score(kg, k, field, idx):
    if field in k:
        return int(k[field])
    i = int(k["knowledge_id"][1:]) - 1
    return S.KOBJ[i][1][idx]


def _cov(kg, k):
    if "coverage" in k:
        ct = k["coverage_target"] if k["coverage_target"] is not None else k["coverage"]
        at = k["access_target"] if k["access_target"] is not None else k["access"]
        return k["coverage"], k["access"], ct, at
    i = int(k["knowledge_id"][1:]) - 1
    _, _, _, c0, a0, c1, a1, _, _ = S.KOBJ[i]
    return c0, a0, c1, a1


# ------------------------------------------------------------------ процеси
def processes(kg, uid, inv, from_db, managed, link):
    rows = kg.processes(uid) if managed else []
    if rows:
        procs = {r["name"]: {"need": __import__("json").loads(r["need_scores"]), "feas": __import__("json").loads(r["feas_scores"]),
                             "safety": bool(r["safety"])} for r in rows}
    else:
        procs = S.PROCESSES["B"]
    st.markdown("Потреба в трансформації і здійсненність змін (формула (1) статті 2): бали 1-5 власників процесів, "
                "межа груп 50 %. Ваги рівні як явне припущення; змініть їх, щоб побачити стійкість груп.")
    with st.expander("Ваги критеріїв (сума кожного виміру нормується до 1)"):
        cols = st.columns(5)
        nw = {k: pw(cols[i].number_input, f"pr_nw{k}", float(S.NEED_W[k]), S.NEED_LABELS[k], 0.0, 1.0, step=0.05)
              for i, k in enumerate(S.NEED_W)}
        cols = st.columns(4)
        fw = {k: pw(cols[i].number_input, f"pr_fw{k}", float(S.FEAS_W[k]), S.FEAS_LABELS[k], 0.0, 1.0, step=0.05)
              for i, k in enumerate(S.FEAS_W)}
        reset_button("Відновити рівні ваги", "pr_", "pr")
    if sum(nw.values()) <= 0 or sum(fw.values()) <= 0:
        st.error("Сума ваг кожного виміру має бути додатною.")
        return
    nw = {k: v / sum(nw.values()) for k, v in nw.items()}
    fw = {k: v / sum(fw.values()) for k, v in fw.items()}
    if not procs:
        st.info("Бізнес-процесів не внесено.")
        return
    calc = S.process_priorities(procs, nw, fw)
    df = pd.DataFrame([{"процес": r["process"], "код": r["process"].split()[0], "потреба, %": round(r["need"] * 100, 1),
                        "здійсненність, %": round(r["feas"] * 100, 1), "група": r["quadrant"]} for r in calc])
    base = alt.Chart(df).mark_point(size=140, filled=True, color=UI.NAVY).encode(
        x=alt.X("здійсненність, %:Q", scale=alt.Scale(domain=[0, 100]), title="Здійсненність змін, %"),
        y=alt.Y("потреба, %:Q", scale=alt.Scale(domain=[0, 100]), title="Потреба в трансформації, %"),
        shape=alt.Shape("група:N", sort=QUAD_ORDER),
        tooltip=["процес", "потреба, %", "здійсненність, %", "група"])
    text = alt.Chart(df).mark_text(dx=8, dy=-8, align="left", fontSize=11).encode(
        x="здійсненність, %:Q", y="потреба, %:Q", text=alt.Text("код:N"))
    rules = alt.Chart(pd.DataFrame({"v": [50]})).mark_rule(strokeDash=[4, 4], color="#94A3B8")
    # підписи груп (функція quadrant методики: межа 50 %; процеси, пов’язані з безпекою, - обов’язковий захист)
    qlab = pd.DataFrame([{"x": 97, "y": 97, "t": "першочерговий", "a": "right"}, {"x": 3, "y": 97, "t": "підготовчий", "a": "left"},
                         {"x": 97, "y": 3, "t": "поточний", "a": "right"}, {"x": 3, "y": 3, "t": "відкладений", "a": "left"}])
    ql = alt.layer(*[alt.Chart(qlab[qlab.a == a]).mark_text(color="#94A3B8", fontSize=11, align=a, baseline="middle")
                     .encode(x="x:Q", y="y:Q", text="t:N") for a in ("left", "right")])
    st.altair_chart((ql + base + text + rules.encode(x=alt.X("v:Q", title=None)) + rules.encode(y=alt.Y("v:Q", title=None)))
                    .properties(height=420).configure_view(strokeWidth=0)
                    .configure_axis(gridColor="#F1F5F9", labelColor=UI.MUTED, titleColor=UI.MUTED, domainColor=UI.LINE),
                    use_container_width=True)
    st.markdown(UI.table(["процес", "потреба, %", "здійсненність, %", "група"],
                         [[r["процес"], num(r["потреба, %"]), num(r["здійсненність, %"]), r["група"]] for _, r in df.iterrows()],
                         numeric=(1, 2)), unsafe_allow_html=True)


# ------------------------------------------------------------------ портфель
def portfolio_calc(kg, uid, inv, from_db, managed, budget):
    if managed and from_db:
        return kg.preservation_portfolio(uid, budget)
    return portfolio_from_inventory(inv, budget)


def incomplete_notes(pf):
    """Повідомлення про заходи, які не беруть участі в оптимізації через неповні дані."""
    for k in pf.get("blocked_mandatory", []):
        st.error(f"Обов’язковий захід щодо знання \"{k['title']}\" (пов’язане з безпекою) має неповні дані: "
                 f"{'; '.join(k['incomplete_reasons'])}. Портфель не сформовано: доповніть оцінку.")
    for k in pf.get("incomplete", []):
        if not k["safety"]:
            st.info(f"Захід щодо знання \"{k['title']}\" не враховано в портфелі: {'; '.join(k['incomplete_reasons'])}. "
                    "Ефект збереження для нього не припускається.")


def portfolio(kg, uid, inv, from_db, managed, link):
    st.markdown("Портфель заходів збереження у межах фонду робочого часу носіїв і фахівців (формула (5) статті 2): "
                "максимум сумарного зниження ІКЗ за верхньою межею ймовірності; заходи щодо знань, пов’язаних з безпекою, "
                "обов’язкові. Розв’язок - повний перебір наборів.")
    budget = pw(st.slider, "pf_budget", 40, "Фонд робочого часу, год", 0, 100, step=4)
    pf = portfolio_calc(kg, uid, inv, from_db, managed, budget)
    if not pf["eligible"]:
        st.info("Немає знань з активними носіями і визначеним заходом збереження: портфель збереження порожній.")
    eff_of = lambda k: k["calc"]["V"] * (k["calc"]["e1"] - k["calc"]["e0"]) * min(k["calc"]["qs"]) * 100
    if pf["eligible"]:
        st.markdown(UI.table(["знання", "захід", "год", "ефект, в. п.", "обов’язковий", "у портфелі"],
                             [[k["title"], k.get("measure_text") or "-", num(k["measure_hours"], 0), num(eff_of(k)),
                               "так" if k["safety"] else "", "так" if k in pf["selected"] else ""] for k in pf["eligible"]],
                             numeric=(2, 3)), unsafe_allow_html=True)
        ranked = sorted(pf["eligible"], key=lambda k: -eff_of(k))
        st.markdown(UI.bars([{"label": k["title"], "value": eff_of(k), "text": f"{num(eff_of(k))} в. п. · "
                              f"{num(k['measure_hours'], 0)} год", "color": UI.NAVY if k in pf["selected"] else "#CBD5E1"}
                             for k in ranked], max(eff_of(k) for k in ranked) or 1,
                            legend=[("c", "у портфелі", UI.NAVY), ("c", "не обрано", "#CBD5E1")]), unsafe_allow_html=True)
    incomplete_notes(pf)
    if pf.get("blocked_mandatory"):
        pass
    elif pf["best"] is None:
        st.warning("Допустимого портфеля немає: обов’язкові заходи щодо знань, пов’язаних з безпекою, не вміщуються у фонд. "
                   "Потрібен додатковий ресурс або інший спосіб виконання обов’язкового заходу.")
    elif pf["eligible"]:
        st.success(f"Обрано заходів: {len(pf['selected'])}, використано {num(pf['best']['hours'], 0)} год, сумарне зниження "
                   f"ІКЗ {num(pf['best']['effect'] * 100)} в. п.")
    for k in pf["deficits"]:
        st.info(f"\"{k['title']}\" не має активного носія: це наявний дефіцит, тож портфель збереження його не охоплює. "
                "Потрібне відновлення компетенції окремим рішенням керівника.")



# ------------------------------------------------------------------ стан сценарію (показ)
def _scenario_status(chg, ref_text, what="припущення"):
    if chg:
        st.warning(f"Змінені в цьому сеансі {what} (власний сценарій): " +
                   "; ".join(f"{lab}: {_fmt(r)} → {_fmt(c)}" for lab, r, c in chg))
    else:
        st.caption(ref_text)


def _fmt(v):
    if isinstance(v, float) and abs(v) < 10:
        return num(v, 2)
    return num(v, 0) if _shown(v) else "-"


# ------------------------------------------------------------------ результативність
def effectiveness(kg, uid, inv, from_db, managed, link):
    st.markdown("Ступінь досягнення цілі r = min(1; max(0; (a − b)/(t − b))), індекси груп, інтегральний індекс ІРТ з "
                "рівними вагами груп і межі за неповних даних (формули (1)-(3) статті 3). Значення пілоту умовного "
                "підприємства Б ілюстративні. Порожня клітинка означає відсутні дані.")
    store = _store()
    ver = store.get(AS.PREFIX + "eff_ver", 0)
    k = f"{AS.PREFIX}eff_editor_{ver}"
    if k not in st.session_state:          # перше відображення або повернення на вкладку: база = збережені значення
        ver += 1
        store[AS.PREFIX + "eff_ver"] = ver
        k = f"{AS.PREFIX}eff_editor_{ver}"
        store[AS.PREFIX + "eff_base"] = AS.eff_rows(store)
    ed = st.data_editor(pd.DataFrame(store[AS.PREFIX + "eff_base"], columns=list(AS.EFF_COLS)),
                        disabled=["група", "показник", "напрям"], hide_index=True, use_container_width=True, key=k)
    rows = ed.to_dict("records")
    store[AS.EFF_KEY] = rows
    chg = AS.eff_changes(rows)
    if chg:
        st.warning("Змінені в цьому сеансі значення пілоту (власний сценарій): " + "; ".join(chg))
        reset_button("Відновити ілюстративні значення пілоту", "eff_", "eff")
    else:
        st.caption("Ілюстративні значення пілоту умовного підприємства Б (розділ 3 дисертації).")
    try:
        e = AS.eff_calc(rows)
    except ValueError as ex:
        st.error(f"Некоректні значення: {ex}")
        return
    m = st.columns(4)
    m[0].metric("ІРТ", pc(e["irt"]) + " %" if e["irt"] is not None else "не визначено")
    lo, hi = e["irt_bounds"]
    m[1].metric("Межі за неповних даних", f"{pc(lo)}-{pc(hi)} %")
    m[2].metric("Рівень", e["level"])
    m[3].metric("Погіршення", len(e["deteriorations"]))
    if e["irt"] is not None and S.irt_level(lo) != S.irt_level(hi):
        st.info("Межі індексу належать різним рівням: у правилах рішення застосовується нижчий рівень (нижня межа).")
    st.markdown(UI.bars([{"label": f"Група \"{g}\"", "value": (v or 0) * 100,
                          "text": (pc(v) + " %" if v is not None else "не визначено") +
                          f' · межі {pc(e["group_bounds"][g][0])}-{pc(e["group_bounds"][g][1])} %'}
                         for g, v in e["groups"].items()], 100), unsafe_allow_html=True)
    if e["deteriorations"]:
        st.warning("Погіршення не компенсуються індексом і розглядаються в правилах рішення: " + "; ".join(e["deteriorations"]))


# ------------------------------------------------------------------ економіка
def economics(kg, uid, inv, from_db, managed, link):
    st.markdown("Фінансовий і економічний потоки та чиста приведена вартість (формули (4)-(5) статті 3): вивільнений час "
                "дає гроші лише в частці коефіцієнта реалізації; вартість внутрішнього часу враховано в економічній оцінці.")
    store = _store()
    c = st.columns(2)
    a = pw(c[0].radio, "econ_a", AS.PILOT_ENTERPRISE, "Умовне підприємство", ["B", "A"], format_func=lambda x: S.ARCH[x]["name"])
    sc = pw(c[1].radio, "econ_sc", S.BASE, "Сценарій", S.SC, horizontal=True)
    cur0, ref = AS.econ_inputs(store, a, sc)
    p = f"econ_{a}_{sc}_"
    with st.expander("Припущення сценарію (змінюються лише в цьому сеансі)", expanded=True):
        x = st.columns(4)
        pw(x[0].slider, p + "rho", ref["rho"], "Коефіцієнт реалізації вивільненого часу", 0.0, 1.0, step=0.05)
        pw(x[1].slider, p + "alpha", ref["alpha"], "Частка внутрішнього часу, оплачувана додатково", 0.0, 1.0, step=0.05)
        pw(x[2].number_input, p + "ds", ref["ds"], "Скорочення часу пошуку, хв на зміну", 0.0, 60.0, step=0.5)
        pw(x[3].number_input, p + "cost_mult", ref["cost_mult"], "Множник витрат", 0.1, 3.0, step=0.05)
        y = st.columns(4)
        pw(y[0].number_input, p + "w", ref["w"], "Оплата години, грн", 50.0, 1000.0, step=1.0)
        pw(y[1].number_input, p + "platform", ref["platform"], "Платформа на рік, грн", 0.0, 1e6, step=5000.0)
        pw(y[2].number_input, p + "setup", ref["setup"], "Налаштування в році 0, грн", 0.0, 1e6, step=5000.0)
        pw(y[3].slider, p + "coord_fte", ref["coord_fte"], "Координатор знань, частка ставки", 0.0, 1.0, step=0.05)
    cur, ref = AS.econ_inputs(store, a, sc)
    chg = AS.changes(cur, ref)
    _scenario_status(chg, f"Вихідні припущення дисертації: {S.ARCH[a]['name']}, сценарій \"{sc}\"."
                     + (" Значення збігаються з табл. 4 статті 3." if sc == S.BASE else ""))
    if chg:
        reset_button("Відновити вихідні припущення цього сценарію", p, "econ")
    try:
        calc = AS.econ_calc(a, sc, cur)
    except ValueError as ex:
        st.error(f"Некоректні значення: {ex}")
        return
    e, over, arch = calc["result"], calc["over"], calc["arch"]
    m = st.columns(4)
    m[0].metric("Фінансова NPV, тис. грн", k1(e["npv_fin"]))
    m[1].metric("Економічна NPV, тис. грн", k1(e["npv_eco"]))
    m[2].metric("Окупність фінансова, років", num(e["pb_fin"]) if e["pb_fin"] is not None else "не досягнуто")
    m[3].metric("Рентабельність фінансова, %", pc(e["roi_fin"]) if e["roi_fin"] is not None else "-")
    st.caption("Значення округлено лише для показу; правила рішення використовують неокруглені значення.")
    # назви полів Vega-Lite - лише безпечні ідентифікатори: крапка в назві ("тис. грн") читається як доступ до
    # вкладеного поля, і графік лишається порожнім; українські назви - у заголовках осей, легенди і підказок
    cum = pd.DataFrame({"year": list(range(len(e["fin"]))) * 2,
                        "npv_thousand_uah": [v / 1000 for v in e["cum_fin"]] + [v / 1000 for v in e["cum_eco"]],
                        "flow": ["фінансовий"] * len(e["fin"]) + ["економічний"] * len(e["eco"])})
    st.altair_chart(alt.Chart(cum).mark_line(point=True, color=UI.NAVY).encode(
        x=alt.X("year:O", title="Рік", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("npv_thousand_uah:Q", title="тис. грн"),
        strokeDash=alt.StrokeDash("flow:N", title="Потік"),
        tooltip=[alt.Tooltip("year:O", title="Рік"), alt.Tooltip("flow:N", title="Потік"),
                 alt.Tooltip("npv_thousand_uah:Q", title="Накопичений потік, тис. грн", format=",.1f")])
        .properties(height=260, title="Накопичений дисконтований потік"), use_container_width=True)
    sw = S.switching_values(a, over, arch=arch, sc=sc)
    st.caption(f"Граничні значення для фінансової NPV = 0 (сценарій \"{sc}\", поточні припущення): коефіцієнт реалізації "
               f"{pc(sw['rho']) + ' %' if sw['rho'] is not None else 'немає в [0; 1]'}, скорочення пошуку "
               f"{num(sw['ds']) + ' хв на зміну' if sw['ds'] is not None else 'немає в [0; 60] хв на зміну'}.")
    if sc == S.BASE:
        st.markdown("**Чутливість фінансової NPV (від песимістичного до оптимістичного значення параметра)**")
        st.caption("Точка відліку: базовий умовний сценарій, " + S.ARCH[a]["name"] + (
            " з вихідними припущеннями дисертації." if not chg else
            ", з припущеннями цього сеансу (" + "; ".join(lab for lab, _, _ in chg) + ")."))
        tor = S.tornado(a, arch=arch, over=over)
        tdf = pd.DataFrame([{"param": r["param"], "npv_thousand_uah": r[k] / 1000, "bound": lab}
                            for r in tor for k, lab in (("npv_lo", "песимістичне"), ("npv_hi", "оптимістичне"))])
        st.altair_chart(alt.Chart(tdf).mark_bar().encode(
            y=alt.Y("param:N", sort=[r["param"] for r in tor], title="Параметр", axis=alt.Axis(title=None, labelLimit=260)),
            # без накопичення: кожна смуга - окреме значення NPV від нуля; два значення параметра - поруч (yOffset),
            # тож однакові за знаком значення не складаються і не перекриваються
            x=alt.X("npv_thousand_uah:Q", title="Фінансова NPV, тис. грн", stack=None),
            yOffset=alt.YOffset("bound:N", sort=["песимістичне", "оптимістичне"], title="Значення параметра"),
            color=alt.Color("bound:N", title="Значення параметра", sort=["песимістичне", "оптимістичне"],
                            scale=alt.Scale(range=["#A9B8C9", UI.NAVY])),
            tooltip=[alt.Tooltip("param:N", title="Параметр"), alt.Tooltip("bound:N", title="Значення"),
                     alt.Tooltip("npv_thousand_uah:Q", title="Фінансова NPV, тис. грн", format=",.1f")])
            .properties(height=330), use_container_width=True)
    else:
        st.caption("Діаграму чутливості побудовано для базового сценарію: оберіть \"базовий умовний\".")
    st.markdown("**Порогова умова доцільності функцій ШІ (формула (6) статті 3)**")
    X = S.AI_EXAMPLE
    z = st.columns(6)
    Q = pw(z[0].number_input, "ai_Q", X["Q"], "Запити на місяць", 1, 100000)
    dt = pw(z[1].number_input, "ai_dt", float(X["t0"] - X["t1"]), "Скорочення часу на запит, хв", 0.0, 120.0, step=0.5)
    C = pw(z[2].number_input, "ai_C", float(X["C"]), "Вартість години, грн", 1.0, 5000.0)
    rr = pw(z[3].slider, "ai_rho", X["rho"], "Коефіцієнт реалізації", 0.05, 1.0, step=0.05)
    I0 = pw(z[4].number_input, "ai_I0", float(X["I0"]), "Разові витрати, грн", 0.0, 1e7, step=1000.0)
    O = pw(z[5].number_input, "ai_O", float(X["O"]), "Річні витрати, грн", 0.0, 1e7, step=1000.0)
    inc = S.ai_increment(Q, dt, C, rr, I0, O, X["r"], X["T"])
    thr = S.dt_min(Q, C, rr, I0, O, X["r"], X["T"])
    st.info(f"Мінімальне скорочення часу на запит: {num(thr, 1)} хв. Приріст фінансової NPV за {num(dt, 1)} хв: "
            f"{k1(inc['npv'])} тис. грн. Функції ШІ доцільні, якщо виміряне скорочення перевищує поріг.")


# ------------------------------------------------------------------ правила рішення
def decision(kg, uid, inv, from_db, managed, link):
    st.markdown("Впорядковані правила рішення (табл. 3.25 дисертації): кроки перевіряють по черзі, спрацьовує перший. "
                "Високий індекс не компенсує порушень безпеки чи від’ємного економічного результату.")
    store = _store()
    demo = os.environ.get("KG_DEFENCE") == "1"
    gk = pw(st.radio, "dec_gates", "виконано" if demo else "невідомо",
            "Умови запуску і обов’язкові вимоги безпеки (підтверджує керівник)", list(AS.GATES), horizontal=True,
            help="Невідомий стан прирівнюється до невиконання (крок 1). Поки керівник не підтвердив умови, стан невідомий.")
    gates = AS.GATES[gk]
    if demo and gk == "виконано" and not st.session_state.get(AS.PREFIX + "dec_gates_touched"):
        st.caption("Ілюстративне припущення демонстрації: умови запуску умовного підприємства Б вважаються виконаними. "
                   "У реальному застосуванні їх підтверджує керівник; без підтвердження стан \"невідомо\" дає крок 1.")
    if gk != ("виконано" if demo else "невідомо"):
        st.session_state[AS.PREFIX + "dec_gates_touched"] = True
    manual_on = pw(st.toggle, "dec_manual", False, "Ручне коригування вхідних значень (не розрахунок сценарію)")
    computed = AS.decision_inputs(store, gates)
    manual = None
    if manual_on:
        cv = computed["computed"]
        st.warning("Ручне коригування: значення нижче введено вручну. Рішення не є результатом розрахунку сценарію.")
        d = st.columns(4)
        manual = {
            "npv_fin": pw(d[0].number_input, "dec_m_nf", float(cv["npv_fin"]), "Фінансова NPV, грн", -1e9, 1e9,
                          step=1000.0, format="%.2f"),
            "npv_eco": pw(d[1].number_input, "dec_m_ne", float(cv["npv_eco"]), "Економічна NPV, грн", -1e9, 1e9,
                          step=1000.0, format="%.2f"),
            "irt": pw(d[2].number_input, "dec_m_irt", float((cv["irt"] or 0) * 100), "ІРТ, %", 0.0, 100.0, step=0.1,
                      format="%.3f") / 100,
            "deteriorations": pw(d[3].checkbox, "dec_m_det", bool(cv["deteriorations"]), "Є неусунені погіршення")}
        reset_button("Повернути розраховані значення", "dec_m_", "dec_m")
    r = AS.decision_inputs(store, gates, manual)
    v = r["values"]
    st.markdown("**Вхідні значення рішення**" + (" (ручне коригування)" if r["manual"] else
                f" (розрахунок: умовне підприємство Б, сценарій \"{r['scenario']}\")"))
    m = st.columns(4)
    m[0].metric("Фінансова NPV, тис. грн", k1(v["npv_fin"]))
    m[1].metric("Економічна NPV, тис. грн", k1(v["npv_eco"]))
    m[2].metric("ІРТ для рішення", pc(v["irt"]) + " %" if v["irt"] is not None else "не визначено")
    m[3].metric("Неусунені погіршення", "так" if v["deteriorations"] else "ні")
    if not r["manual"]:
        if r["econ_selection_enterprise"] != AS.PILOT_ENTERPRISE:
            st.info("В економіці обрано умовне підприємство А, але пілот і правила рішення розділу 3 описано для умовного "
                    "підприємства Б, тому тут використано припущення підприємства Б для того самого сценарію.")
        src = []
        src.append("економіка: " + ("вихідні припущення дисертації" if not r["econ_changes"] else
                                     "змінено в сеансі (" + "; ".join(lab for lab, _, _ in r["econ_changes"]) + ")"))
        src.append("результативність: " + ("ілюстративний пілот" if not r["eff_changes"] else
                                            "змінено в сеансі (" + "; ".join(r["eff_changes"]) + ")"))
        st.caption("Джерела: " + " · ".join(src) + ".")
        if r["eff_error"]:
            st.error(f"Дані результативності некоректні: {r['eff_error']}")
        if r["irt_lower_level_rule"]:
            st.caption(f"Межі індексу {pc(r['irt_bounds'][0])}-{pc(r['irt_bounds'][1])} % належать різним рівням, тому "
                       "застосовано нижню межу (правило для нижчого рівня).")
    for name, val in (("Фінансова", v["npv_fin"]), ("Економічна", v["npv_eco"])):
        if AS.finite(val) and abs(val) < 50:
            st.caption(f"{name} NPV близька до межі беззбитковості ({num(val, 2)} грн): знак визначено за неокругленим "
                       "значенням; перевірте граничні значення (табл. Г.7 дисертації).")
    cond, act = S.DECISION_RULES[r["step"]]
    st.success(f"Крок {r['step']}: {act}")
    st.caption(f"Умова: {cond}." + (f" Причина: {r['why']}." if r["why"] else "")
               + " Рішення ухвалено за неокругленими значеннями.")
    steps_ = list(S.DECISION_RULES.items())
    st.markdown(UI.table(["крок", "умова", "рішення"], [[k, c_[0], c_[1]] for k, c_ in steps_], numeric=(0,),
                         highlight=[k for k, _ in steps_].index(r["step"])), unsafe_allow_html=True)
    reset_button("Відновити всі вихідні припущення аналітики", "", "all")
