# -*- coding: utf-8 -*-
"""Браузерна регресійна перевірка управлінської аналітики (версія 1.1): кожна вкладка, еталонні значення реєстрів,
зміна вхідних даних і поширення результату між вкладками в межах ОДНОГО сеансу, відновлення вихідних припущень.

Запуск (після source ./runtime_env.sh):
  "$KG_VENV/bin/python" -I tools/e2e_analytics.py [--port 8631] [--shots <тека>] [--json <файл>]
Працює на тимчасовій одноразовій базі (demo/seed_defence.py у системній тимчасовій теці), застосунок слухає лише
127.0.0.1. Кожна перевірка - явне порівняння очікуваного і фактичного значення; код виходу 1, якщо хоч одна не пройшла.

Джерела очікуваних значень:
- вихідні припущення: числа реєстрів статей 2 і 3 (табл. 4 статті 3: фінансова NPV Б -5,8, економічна 454,4 тис. грн;
  ІРТ 58,9 %; портфель 40 год: 25,2 в. п.; найбільша критичність 23,0 %);
- змінене скорочення часу пошуку: окрема замкнена формула приросту фінансової NPV (не функція econ застосунку):
  ΔNPV = ρ · L_cov · Δs · 240/60 · w · 1,22 · Σ ramp_t / 1,1^t;
- правила рішення: decide_checked з неокругленими значеннями.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
from kg.methodology import scenarios as S  # noqa: E402

# реєстри (стаття 3, табл. 4; стаття 2) - незалежні від коду застосунку числа
REG = {"fin_B_base": "-5,8", "eco_B_base": "454,4", "fin_B_opt": "1 610,1", "eco_B_opt": "2 119,1", "irt": "58,9 %",
       "portfolio40": "25,2", "top_ikz": "23,0 %", "fin_A_base": "-196,3"}


def npv_fin_after_ds(ds_new):
    """Незалежний розрахунок: фінансова NPV Б (базовий сценарій) після зміни скорочення часу пошуку."""
    base_fin = -5766.993803939964          # реєстр A3 (неокруглене значення базового сценарію Б з run_ch3.py)
    rho, L_cov, ds0, w, ramp = 0.4, 70, 5.0, 207.24, [0.5, 1, 1, 1, 1]
    disc = sum(r / 1.1 ** t for t, r in enumerate(ramp, 1))
    return base_fin + rho * L_cov * (ds_new - ds0) * 240 / 60 * w * 1.22 * disc


def fmt_k(x):
    from decimal import ROUND_HALF_UP, Decimal
    d = Decimal(repr(round(x / 1000, 9))).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{d:,.1f}".replace(",", " ").replace(".", ",")


def free(p):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", p)) != 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8631)
    ap.add_argument("--shots")
    ap.add_argument("--json")
    a = ap.parse_args()
    if not free(a.port):
        sys.exit(f"port {a.port} busy")
    tmp = Path(tempfile.mkdtemp(prefix="kg_e2e_an_"))
    work = tmp / "state_defence"
    subprocess.run([sys.executable, "-I", str(ROOT / "demo" / "seed_defence.py")], check=True,
                   env=dict(os.environ, KG_DEFENCE_STATE=str(work)), capture_output=True)
    env = dict(os.environ, KG_DB=str(work / "kg_defence.sqlite"), KG_DEMO="1", KG_DEFENCE="1", KG_APPROVAL_MODE="owner",
               KG_LIVE_MODELS="0", KG_MEDIA_DIR=str(work / "media_uploads"), KG_RUN_DIR=str(work))
    proc = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "app" / "streamlit_app.py"),
                             "--server.address", "127.0.0.1", "--server.port", str(a.port), "--server.headless", "true",
                             "--browser.gatherUsageStats", "false", "--theme.base", "light", "--client.toolbarMode", "viewer"],
                            cwd=str(ROOT), env=env, stdout=open(tmp / "streamlit.log", "w"), stderr=subprocess.STDOUT)
    checks = []
    shots = Path(a.shots) if a.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    try:
        for _ in range(80):
            if not free(a.port):
                break
            time.sleep(0.5)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = p.chromium.launch()
            pg = br.new_page(viewport={"width": 1400, "height": 1100})

            def idle():
                time.sleep(1.2)
                pg.wait_for_function("() => !document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=60000)
                time.sleep(0.8)

            def check(name, expected, actual):
                exc = pg.locator('[data-testid="stException"]').count()
                ok = (expected == actual) and exc == 0
                checks.append({"check": name, "expected": expected, "actual": actual, "exceptions": exc, "ok": ok})

            def metric(label):
                m = pg.locator('[data-testid="stMetric"]').filter(
                    has=pg.locator('[data-testid="stMetricLabel"]', has_text=re.compile("^" + re.escape(label) + "$")))
                if m.count() == 0:
                    return None
                return m.first.locator('[data-testid="stMetricValue"]').inner_text().strip()

            def seg(label):
                pg.locator('[data-testid="stButtonGroup"] button', has_text=re.compile("^" + re.escape(label) + "$")).first.click()
                idle()

            def body():
                return pg.inner_text("body")

            def chart(i):
                """Відмальовані елементи i-го графіка Vega (SVG) і значення з їхніх aria-підписів."""
                return pg.evaluate("""(i) => { const c = [...document.querySelectorAll('[data-testid="stVegaLiteChart"]')][i];
                    if (!c) return null;
                    return {lines: c.querySelectorAll('g.mark-line.role-mark path').length,
                            symbols: c.querySelectorAll('g.mark-symbol.role-mark path').length,
                            rects: c.querySelectorAll('g.mark-rect.role-mark path').length,
                            aria: [...c.querySelectorAll('g.role-mark [aria-label]')].map(p => p.getAttribute('aria-label'))}; }""", i)

            def cum_value(c, year, flow):
                for lab in c["aria"]:
                    m = re.match(r"Рік: (\d+); тис\. грн: ([−\-\d.]+); Потік: ([^;]+)", lab)
                    if m and int(m.group(1)) == year and m.group(3) == flow:
                        return float(m.group(2).replace("−", "-"))
                return None

            def tornado_geometry(expected_rows):
                """Смуги чутливості: кожна починається від нуля, значення одного параметра не перекриваються,
                масштаб однаковий (без накопичення); повертає (перевірки пройдено, пар одного знака)."""
                g = pg.evaluate("""() => { const c = [...document.querySelectorAll('[data-testid="stVegaLiteChart"]')][1];
                    if (!c) return null;
                    const z = [...c.querySelectorAll('g.role-axis-label text')].find(t => t.textContent.trim() === '0');
                    const zr = z ? z.getBoundingClientRect() : null;
                    return {zx: zr ? zr.left + zr.width / 2 : null,
                            bars: [...c.querySelectorAll('g.mark-rect.role-mark path')].map(p => { const r = p.getBoundingClientRect();
                                return {l: r.left, r: r.right, t: r.top, b: r.bottom, a: p.getAttribute('aria-label')}; })}; }""")
                if not g or g["zx"] is None or len(g["bars"]) != 20:
                    return False, None
                zx, rows = g["zx"], {}
                for bar in g["bars"]:
                    f = aria_fields(bar["a"])
                    if not {"Параметр", "Значення параметра", "Фінансова NPV, тис. грн"} <= set(f):
                        return False, None
                    rows.setdefault(f["Параметр"], {})[f["Значення параметра"]] = dict(
                        bar, v=float(f["Фінансова NPV, тис. грн"].replace("−", "-")))
                ok, same = True, 0
                scales, why = [], []
                for prm, d in rows.items():
                    lo, hi = d.get("песимістичне"), d.get("оптимістичне")
                    if not lo or not hi:
                        return False, None
                    for b_ in (lo, hi):
                        b_["far"] = b_["l"] if abs(b_["r"] - zx) <= 1.5 else b_["r"]
                        if min(abs(b_["l"] - zx), abs(b_["r"] - zx)) > 1.5:              # від нуля
                            ok = False
                            why.append(f"not from zero: {prm[:25]} {b_['v']:.1f} l={b_['l']:.1f} r={b_['r']:.1f} zx={zx:.1f}")
                        if abs(b_["v"]) > 100:
                            scales.append(abs(b_["far"] - zx) / abs(b_["v"]))
                    if not (lo["b"] <= hi["t"] + 0.5 or hi["b"] <= lo["t"] + 0.5):     # не перекриваються
                        ok = False
                        why.append(f"overlap: {prm[:25]}")
                    if (lo["v"] < 0) == (hi["v"] < 0):
                        same += 1
                    exp = expected_rows.get(prm)
                    if not (exp is not None and abs(exp["npv_lo"] / 1000 - lo["v"]) < 0.01 and abs(exp["npv_hi"] / 1000 - hi["v"]) < 0.01):
                        ok = False
                        why.append(f"value: {prm[:25]} got {lo['v']:.2f}/{hi['v']:.2f}")
                # однаковий масштаб без накопичення: кінець кожної смуги в межах 2 px від масштабу, оціненого за довгими
                # смугами; для пар одного знака накопичення зсунуло б кінець на довжину іншої смуги (перевіряється, що
                # цей зсув більший за допуск, тобто перевірка розрізняє накопичення)
                if not scales:
                    ok = False
                    why.append("no long bars for scale")
                else:
                    sc_ = sorted(scales)[len(scales) // 2]
                    for prm, d in rows.items():
                        lo, hi = d["песимістичне"], d["оптимістичне"]
                        for b_ in (lo, hi):
                            if abs(abs(b_["far"] - zx) - sc_ * abs(b_["v"])) > 2.0:
                                ok = False
                                why.append(f"scale: {prm[:25]} {abs(b_['far'] - zx):.1f}px vs {sc_ * abs(b_['v']):.1f}px")
                        if (lo["v"] < 0) == (hi["v"] < 0) and sc_ * min(abs(lo["v"]), abs(hi["v"])) <= 2.0:
                            why.append(f"same-sign pair too short to discriminate stacking: {prm[:25]}")
                print("tornado geometry:", "ok" if ok else why[:6], flush=True)
                return ok, same

            def aria_fields(lab):
                """aria-підпис Vega "ключ: значення; ..." -> словник (порядок полів не має значення)."""
                out = {}
                for part in (lab or "").split("; "):
                    k, sep, v = part.partition(": ")
                    if sep:
                        out.setdefault(k.strip(), v.strip())
                return out

            def tor_value(c, param, bound):
                for lab in c["aria"]:
                    f = aria_fields(lab)
                    if f.get("Параметр") == param and f.get("Значення параметра") == bound and "Фінансова NPV, тис. грн" in f:
                        return float(f["Фінансова NPV, тис. грн"].replace("−", "-"))
                return None

            def shot(n):
                if shots:
                    pg.screenshot(path=str(shots / f"an_{n}.png"), full_page=True)

            pg.goto(f"http://localhost:{a.port}/?page=analytics&tab=overview&user=mgr_b")
            pg.wait_for_selector('[data-testid="stAppViewContainer"]', timeout=60000)
            idle()
            # ---- огляд
            check("огляд: критичних знань", "6", metric("Критичних знань"))
            check("огляд: без носія (дефіцит)", "1", metric("Без носія (дефіцит)"))
            check("огляд: найбільша критичність (реєстр)", REG["top_ikz"], metric("Найбільша критичність"))
            check("огляд: результативність пілоту (реєстр)", REG["irt"], metric("Результативність пілоту (ІРТ)"))
            shot("overview")
            # ---- критичні знання: калькулятор реагує на зміну бала
            seg("Критичні знання")
            check("знання: заголовок калькулятора", True, "Калькулятор для одного знання" in body())
            v0 = metric("Вагомість V")
            check("знання: вагомість З1 (реєстр 83,3 %)", "83,3 %", v0)
            sl = pg.get_by_role("slider").first          # "Наслідки недоступності, бал" (4)
            sl.focus()
            sl.press("ArrowRight")
            idle()
            exp_v = S.significance(5, 4, 5)
            check("знання: вагомість після зміни бала наслідків 4 -> 5", f"{exp_v * 100:.1f}".replace(".", ",") + " %",
                  metric("Вагомість V"))
            shot("knowledge")
            # ---- процеси
            seg("Процеси")
            t = body()
            exp_q = {r["process"].split()[0]: r["quadrant"] for r in S.process_priorities(S.PROCESSES["B"])}
            check("процеси: групи всіх шести процесів присутні", True, all(q in t for q in set(exp_q.values())))
            # ---- портфель: фонд 40 год і недосяжний фонд
            seg("Заходи збереження")
            m = re.search(r"сумарне зниження ІКЗ ([\d,]+) в\. п\.", body())
            check("портфель: 40 год (реєстр 25,2 в. п.)", REG["portfolio40"], m.group(1) if m else None)
            sl = pg.get_by_role("slider").first
            sl.focus()
            for _ in range(6):
                sl.press("ArrowLeft")                     # 40 -> 16 год: обов’язковий захід 20 год не вміщується
            idle()
            check("портфель: 16 год - допустимого портфеля немає", True, "Допустимого портфеля немає" in body())
            shot("portfolio16")
            # ---- результативність: еталон, потім зміна клітинки
            seg("Результативність")
            check("результативність: ІРТ (реєстр)", REG["irt"], metric("ІРТ"))
            check("результативність: погіршень (реєстр 2)", "2", metric("Погіршення"))
            grid = pg.locator('[data-testid="stDataFrame"]').first
            box = grid.bounding_box()
            # клітинка "фактичне" рядка "Повторювані помилки" (рядок 7; висота заголовка і рядка 35 px за ширини 1400)
            pg.mouse.dblclick(box["x"] + 725, box["y"] + 35 + 35 * 6 + 17)
            time.sleep(1)
            pg.keyboard.press("Backspace")
            pg.keyboard.type("4", delay=80)
            time.sleep(0.5)
            pg.mouse.click(box["x"] + 10, box["y"] - 40)  # підтвердження правки кліком поза таблицею
            idle()
            eff2 = {g: [(n, b, (4 if n.startswith("Повторювані") else a_), t_, d) for n, b, a_, t_, d in items]
                    for g, items in S.EFF.items()}
            e2 = S.effectiveness(eff2)
            check("результативність: погіршень після зміни (1)", "1", metric("Погіршення"))
            check("результативність: ІРТ після зміни", f"{e2['irt'] * 100:.1f}".replace(".", ",") + " %", metric("ІРТ"))
            check("результативність: позначено власний сценарій", True, "Змінені в цьому сеансі значення пілоту" in body())
            shot("effectiveness_changed")
            # ---- економіка: еталон, зміна, перехід до рішення в тому самому сеансі
            seg("Економіка")
            check("економіка: фінансова NPV Б базовий (реєстр)", REG["fin_B_base"], metric("Фінансова NPV, тис. грн"))
            check("економіка: економічна NPV Б базовий (реєстр)", REG["eco_B_base"], metric("Економічна NPV, тис. грн"))
            check("економіка: позначено вихідні припущення", True, "Вихідні припущення дисертації" in body())
            # графіки: відмальовані елементи і значення (не лише відсутність винятків)
            e_ref = S.econ("B", S.BASE)
            c0 = chart(0)
            check("графік потоку: 2 лінії і 12 точок (роки 0-5, два потоки)", (2, 12),
                  (c0["lines"], c0["symbols"]) if c0 else None)
            check("графік потоку: фінансовий потік у рік 5 = фінансова NPV (реєстр -5,8 тис. грн)", "-5.8",
                  f'{cum_value(c0, 5, "фінансовий"):.1f}' if c0 and cum_value(c0, 5, "фінансовий") is not None else None)
            check("графік потоку: економічний потік у рік 5 = економічна NPV (реєстр 454,4 тис. грн)", "454.4",
                  f'{cum_value(c0, 5, "економічний"):.1f}' if c0 and cum_value(c0, 5, "економічний") is not None else None)
            check("графік потоку: рік 0 фінансовий = модуль розрахунків", f'{e_ref["cum_fin"][0] / 1000:.3f}',
                  f'{cum_value(c0, 0, "фінансовий"):.3f}' if c0 and cum_value(c0, 0, "фінансовий") is not None else None)
            c1 = chart(1)
            tor = {r["param"]: r for r in S.tornado("B")}
            check("графік чутливості: 20 смуг (10 параметрів x 2 значення)", 20, c1["rects"] if c1 else None)
            kp = "Коефіцієнт реалізації вивільненого часу"
            check("графік чутливості: коефіцієнт реалізації, песимістичне = модуль розрахунків",
                  f'{tor[kp]["npv_lo"] / 1000:.3f}', f'{tor_value(c1, kp, "песимістичне"):.3f}' if c1 and tor_value(c1, kp, "песимістичне") is not None else None)
            check("графік чутливості: коефіцієнт реалізації, оптимістичне = модуль розрахунків",
                  f'{tor[kp]["npv_hi"] / 1000:.3f}', f'{tor_value(c1, kp, "оптимістичне"):.3f}' if c1 and tor_value(c1, kp, "оптимістичне") is not None else None)
            inp = pg.get_by_role("spinbutton", name="Скорочення часу пошуку, хв на зміну")
            inp.fill("10")
            inp.press("Enter")
            idle()
            nf = npv_fin_after_ds(10.0)
            check("економіка: фінансова NPV після ds 5 -> 10 (незалежна формула)", fmt_k(nf), metric("Фінансова NPV, тис. грн"))
            check("економіка: позначено змінені припущення", True, "Змінені в цьому сеансі припущення" in body())
            check("економіка: точка відліку чутливості названа", True, "з припущеннями цього сеансу" in body())
            exp_b = {r["param"]: r for r in S.tornado("B", over={"rho": .4, "alpha": .5, "ds": 10.0, "cost_mult": 1.0})}
            exp_same = sum((r["npv_lo"] < 0) == (r["npv_hi"] < 0) for r in exp_b.values())
            okg, same = tornado_geometry(exp_b)
            check("чутливість (Б, змінені припущення): смуги від нуля, без накопичення, без перекриття, значення = модуль",
                  True, okg)
            check("чутливість (Б, змінені припущення): пари одного знака показано окремо", exp_same, same)
            check("чутливість (Б, змінені припущення): у сценарії є пари одного знака", True, exp_same > 0)
            c0b = chart(0)
            check("графік потоку оновився: фінансовий потік у рік 5 після ds 5 -> 10 (незалежна формула)", f"{nf / 1000:.1f}",
                  f'{cum_value(c0b, 5, "фінансовий"):.1f}' if c0b and cum_value(c0b, 5, "фінансовий") is not None else None)
            shot("economics_changed")
            seg("Рішення")
            e_now = S.econ("B", S.BASE, {"rho": .4, "alpha": .5, "ds": 10.0, "cost_mult": 1.0})
            check("рішення: фінансова NPV з вкладки економіки", fmt_k(nf), metric("Фінансова NPV, тис. грн"))
            check("рішення: ІРТ з вкладки результативності", f"{e2['irt'] * 100:.1f}".replace(".", ",") + " %",
                  metric("ІРТ для рішення"))
            step = S.decide_checked(True, e_now["npv_fin"], e_now["npv_eco"], S.irt_for_decision(e2["irt"], e2["irt_bounds"]),
                                    bool(e2["deteriorations"]))[0]
            check("рішення: крок за неокругленими значеннями", f"Крок {step}", re.search(r"Крок \d+", body()).group(0))
            check("рішення: названо джерела (змінено в сеансі)", True, "змінено в сеансі" in body())
            shot("decision_custom")
            # ---- повернення на результативність: правка таблиці збережена
            seg("Результативність")
            check("результативність: правку збережено після переходу між вкладками",
                  f"{e2['irt'] * 100:.1f}".replace(".", ",") + " %", metric("ІРТ"))
            # ---- повернення на економіку: значення збережено (стан віджета не втрачено)
            seg("Економіка")
            check("економіка: введене значення збережено після переходу між вкладками", "10.00",
                  pg.get_by_role("spinbutton", name="Скорочення часу пошуку, хв на зміну").input_value())
            pg.get_by_role("button", name="Відновити вихідні припущення цього сценарію").click()
            idle()
            check("економіка: відновлено вихідні припущення", REG["fin_B_base"], metric("Фінансова NPV, тис. грн"))
            # ---- інший сценарій і інше підприємство
            pg.locator("[data-testid=stRadio]").get_by_text("оптимістичний", exact=True).click()
            idle()
            check("економіка: оптимістичний сценарій Б (реєстр)", REG["fin_B_opt"], metric("Фінансова NPV, тис. грн"))
            pg.locator("[data-testid=stRadio]").get_by_text(S.ARCH["A"]["name"], exact=True).click()
            idle()
            check("економіка: підприємство А, оптимістичний", "342,2", metric("Фінансова NPV, тис. грн"))
            pg.locator("[data-testid=stRadio]").get_by_text("базовий умовний", exact=True).click()
            idle()
            check("економіка: підприємство А, базовий (реєстр)", REG["fin_A_base"], metric("Фінансова NPV, тис. грн"))
            exp_a = {r["param"]: r for r in S.tornado("A")}
            exp_same_a = sum((r["npv_lo"] < 0) == (r["npv_hi"] < 0) for r in exp_a.values())
            okg, same = tornado_geometry(exp_a)
            check("чутливість (А): смуги від нуля, без накопичення, без перекриття, значення = модуль", True, okg)
            check("чутливість (А): пари одного знака показано окремо", exp_same_a, same)
            check("чутливість (А): у сценарії є пари одного знака", True, exp_same_a > 0)
            seg("Рішення")
            check("рішення: при виборі А використано Б (без змішування)", REG["fin_B_base"], metric("Фінансова NPV, тис. грн"))
            check("рішення: пояснення щодо підприємства А", True, "пілот і правила рішення розділу 3 описано для умовного" in body())
            # ---- ручне коригування: від’ємне значення, близьке до нуля
            pg.get_by_text("Ручне коригування вхідних значень (не розрахунок сценарію)").click()
            idle()
            check("рішення: ручний режим позначено", True, "Ручне коригування: значення нижче введено вручну" in body())
            f = pg.get_by_role("spinbutton", name="Фінансова NPV, грн")
            f.fill("-0.01")
            f.press("Enter")
            idle()
            e_eff = S.effectiveness(eff2)
            exp_step = S.decide_checked(True, -0.01, S.econ("B", S.BASE)["npv_eco"],
                                        S.irt_for_decision(e_eff["irt"], e_eff["irt_bounds"]), bool(e_eff["deteriorations"]))[0]
            check("рішення: -0,01 грн показано як -0,0 тис. грн", "-0,0", metric("Фінансова NPV, тис. грн"))
            check("рішення: від’ємна NPV біля нуля лишається від’ємною", f"Крок {exp_step}", re.search(r"Крок \d+", body()).group(0))
            check("рішення: очікуваний крок 4", 4, exp_step)
            shot("decision_manual_near_zero")
            pg.get_by_role("button", name="Відновити всі вихідні припущення аналітики").click()
            idle()
            check("рішення: після повного відновлення - крок 4 за вихідними припущеннями", "Крок 4",
                  re.search(r"Крок \d+", body()).group(0))
            check("рішення: ручний режим вимкнено після відновлення", False,
                  "Ручне коригування: значення нижче введено вручну" in body())
            # ---- умови запуску і безпеки: у демонстрації - позначене ілюстративне припущення; невідомо/не виконано -> крок 1
            check("рішення: припущення демонстрації позначено", True, "Ілюстративне припущення демонстрації" in body())
            for label in ("невідомо", "не виконано"):
                pg.locator("[data-testid=stRadio]").get_by_text(label, exact=True).click()
                idle()
                check(f"рішення: умови запуску \"{label}\" -> крок 1", "Крок 1", re.search(r"Крок \d+", body()).group(0))
            pg.locator("[data-testid=stRadio]").get_by_text("виконано", exact=True).click()
            idle()
            check("рішення: умови підтверджено -> знову крок 4", "Крок 4", re.search(r"Крок \d+", body()).group(0))
            br.close()
    finally:
        proc.terminate()
        proc.wait(timeout=30)
    out = {"checks": checks, "passed": sum(c["ok"] for c in checks), "total": len(checks),
           "all_ok": bool(checks) and all(c["ok"] for c in checks)}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0 if out["all_ok"] else 1)


if __name__ == "__main__":
    main()
