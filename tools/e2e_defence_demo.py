# -*- coding: utf-8 -*-
"""Наскрізна перевірка демонстрації для захисту через справжній браузер (версія 1.1).

Запуск (після source ./runtime_env.sh):
  "$KG_VENV/bin/python" -I tools/e2e_defence_demo.py [--live] [--shots screenshots/defence_v11] [--port 8621]
Працює на ТИМЧАСОВІЙ копії щойно створеної бази demo/state_defence (робоча база демонстрації не змінюється).
Кроки: голосовий запис досвідченого працівника -> проєкт картки ШІ -> фахова перевірка за переліком Д.6 ->
затвердження власником процесу -> пошук і картка для нового працівника -> помічник -> управлінська аналітика ->
деактивація носія знання (ризик утрати) -> резервна копія. Без --live використовується записаний вихід локальних моделей
для голосового запису, а помічник працює в явно позначеному режимі без живої моделі (лише знайдені затверджені джерела).

Кожен крок має явну перевірку: текст сторінки, відсутність винятків Streamlit і, де можливо, стан бази (рішення фахівця і
власника, чинна версія, джерела помічника з журналу). Негативні кроки: працівник і фахівець не можуть затвердити запис,
керівник іншого підрозділу не бачить його в черзі, чернетку не відкрити за прямим посиланням, пошук і помічник не
показують незатверджених записів, на запитання без затверджених знань - відмова.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
Q_SEARCH = "прес падає тиск олива спінена"
Q_ASK = "Чому на пресі падає тиск під час робочого ходу і спінюється олива? Що перевірити і як безпечно діяти?"
Q_NONE = "Квартальна податкова декларація бухгалтерії"
# початкове загальне запитання (до уточнення 18.12.2026) лишається окремою перевіркою стійкості: обидві картки про оливу
# доречні, тому очікування - відповідь лише з дійсними посиланнями на затверджені доступні записи або відмова;
# чи названо нову картку, лише записується (у живому прогоні 2 модель послалася тільки на старішу картку)
Q_BROAD = "На пресі падає тиск під час робочого ходу і олива спінена. Що перевірити і як безпечно діяти?"
Q_CNC = "верстат ЧПК заміна інструмента корекція вильоту"


def free(p):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", p)) != 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--shots")
    ap.add_argument("--port", type=int, default=8621)
    ap.add_argument("--json")
    a = ap.parse_args()
    if not free(a.port):
        sys.exit(f"port {a.port} busy")
    tmp = Path(tempfile.mkdtemp(prefix="kg_e2e_"))
    work = tmp / "state_defence"
    subprocess.run([sys.executable, "-I", str(ROOT / "demo" / "seed_defence.py")], check=True,
                   env=dict(os.environ, KG_DEFENCE_STATE=str(work)))
    db = work / "kg_defence.sqlite"
    from kg.management import ManagedKnowledgeGuardian
    extra = ManagedKnowledgeGuardian(db)          # керівник іншого підрозділу (для негативної перевірки), лише в копії
    extra.add_user("mgr_store", "Керівник складу (умовний)", "manager", "Склад")
    extra.conn.close()

    def q(sql, *args):
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        c.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in c.execute(sql, args)]
        finally:
            c.close()

    def approved_ids():
        return {r["record_id"] for r in q("SELECT record_id FROM records WHERE current_version IS NOT NULL")}

    env = dict(os.environ, KG_DB=str(db), KG_DEMO="1", KG_DEFENCE="1", KG_APPROVAL_MODE="owner",
               KG_LIVE_MODELS="1" if a.live else "0", KG_MEDIA_DIR=str(work / "media_uploads"), KG_RUN_DIR=str(work),
               HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    proc = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "app" / "streamlit_app.py"),
                             "--server.address", "127.0.0.1", "--server.port", str(a.port), "--server.headless", "true", "--browser.gatherUsageStats", "false",
                             "--theme.base", "light", "--client.toolbarMode", "viewer"], cwd=str(ROOT), env=env,
                            stdout=open(tmp / "streamlit.log", "w"), stderr=subprocess.STDOUT)
    steps = []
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
            pg = br.new_page(viewport={"width": 1280, "height": 1000})

            def go(q, wait_text=None, timeout=60000):
                pg.goto(f"http://localhost:{a.port}/?{q}")
                pg.wait_for_selector('[data-testid="stAppViewContainer"]', timeout=60000)
                if wait_text:
                    pg.get_by_text(wait_text).first.wait_for(timeout=timeout)
                time.sleep(2)

            def idle(timeout=600000):
                time.sleep(1.5)
                pg.wait_for_function("() => !document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=timeout)
                time.sleep(1.5)

            def shot(name):
                if shots:
                    pg.screenshot(path=str(shots / f"{name}.png"), full_page=True)

            def ok(name, cond, info=""):
                exc = pg.locator('[data-testid="stException"]').count()
                steps.append({"step": name, "ok": bool(cond) and exc == 0, "info": info, "exceptions": exc})

            def page_text():
                return pg.inner_text("body")

            # 1. фіксація досвіду голосом
            go("page=record&user=w_press", "Розкажіть своїми словами")
            pg.get_by_text("Використати підготовлений синтетичний запис").click()
            pg.get_by_role("button", name="Надіслати").click()
            pg.get_by_text("передано фахівцю з перевірки").first.wait_for(timeout=900000)
            idle()
            body = pg.inner_text("body")
            m = re.search(r"Проєкт картки (KG-[0-9a-f]+)", body)
            rid = m.group(1) if m else None
            shot("01_record_voice")
            ok("1. Голосовий запис -> розшифровка -> проєкт картки ШІ", rid and "Розшифровка" in body, rid or "")

            # 2. проєкт ШІ з позначками для фахівця
            go(f"page=manager&tab=draft&user=rev_b&record={rid}", "Позначки для фахівця")
            shot("02_ai_draft_flags")
            ok("2. Проєкт ШІ з позначками (відсутні відомості, непідтверджені висновки)",
               "підготовлено із застосуванням штучного інтелекту" in pg.inner_text("body"))

            # 3. фахова перевірка за переліком Д.6
            go(f"page=manager&tab=review&user=rev_b&record={rid}", "Контрольний перелік")
            for grp in pg.locator('[data-testid="stRadio"]').all():
                grp.get_by_text("так", exact=True).click()
                time.sleep(0.2)
            pg.get_by_label("Перевірена причина (якщо встановлено)").fill(
                "Підсмоктування повітря через ослаблений хомут на всмоктувальній лінії (демонстраційне рішення фахівця)")
            pg.get_by_label("Обмеження і вимоги безпеки").fill(
                "Перед будь-якими роботами зупинити прес, скинути тиск і заблокувати пуск")
            pg.get_by_role("button", name="Ухвалити рішення").click()
            pg.get_by_text("Запис передано власнику процесу").first.wait_for(timeout=60000)
            idle()
            shot("03_expert_review")
            rv = q("SELECT reviewer_id, decision FROM reviews WHERE record_id=? ORDER BY review_id DESC", rid)
            st3 = q("SELECT state, current_version FROM records WHERE record_id=?", rid)
            ok("3. Фахова перевірка: схвалено, передано власнику процесу",
               rv and rv[0] == {"reviewer_id": "rev_b", "decision": "approve"} and st3[0]["state"] == "review"
               and st3[0]["current_version"] is None, f"{rv[:1]} {st3}")

            # 3a-3g. негативні перевірки до затвердження власником
            go(f"page=manager&tab=draft&user=w_new&record={rid}")
            t = page_text()
            ok("3a. Працівник не відкриває чернетку за прямим посиланням", "Дію заблоковано" in t
               and "Позначки для фахівця" not in t and rid not in t.replace(f"record={rid}", ""))
            go(f"page=kb&tab=history&user=w_new&record={rid}")
            ok("3b. Чернетки немає в історії записів працівника", rid not in page_text())
            go(f"page=manager&tab=approval&user=w_press&record={rid}")
            ok("3c. Працівник (автор) не може затвердити", "Затверджувати може лише керівник" in page_text()
               and pg.get_by_role("button", name="Затвердити як чинну процедуру").count() == 0)
            go(f"page=manager&tab=approval&user=rev_b&record={rid}")
            ok("3d. Фахівець не може обійти власника процесу", "Затверджувати може лише керівник" in page_text()
               and pg.get_by_role("button", name="Затвердити як чинну процедуру").count() == 0)
            go(f"page=manager&tab=approval&user=mgr_store&record={rid}")
            ok("3e. Керівник іншого підрозділу не бачить запису в черзі", "Немає записів, що чекають вашого затвердження"
               in page_text() and pg.get_by_role("button", name="Затвердити як чинну процедуру").count() == 0)
            go(f"page=manager&tab=review&user=rev_b&record={rid}")
            ok("3f. Повторна фахова перевірка тієї самої версії недоступна", rid not in page_text().split("Останні рішення")[0])
            ok("3g. Після негативних спроб запис досі не чинний",
               q("SELECT current_version FROM records WHERE record_id=?", rid)[0]["current_version"] is None
               and not q("SELECT 1 FROM owner_approvals WHERE record_id=?", rid))

            # 4. до затвердження власником картка не видна
            go(f"page=kb&user=w_new&q={Q_SEARCH}")
            idle()
            hidden = rid not in pg.inner_text("body")
            ok("4. До затвердження власником картки немає в пошуку", hidden)

            # 5. затвердження власником процесу
            go(f"page=manager&tab=approval&user=mgr_b&record={rid}", "Фахову перевірку пройдено")
            shot("05_owner_queue")
            pg.get_by_role("button", name="Затвердити як чинну процедуру").click()
            pg.get_by_text("Запис затверджено і опубліковано").first.wait_for(timeout=60000)
            idle()
            oa = q("SELECT owner_id, decision FROM owner_approvals WHERE record_id=?", rid)
            ok("5. Затвердження власником процесу -> публікація",
               oa == [{"owner_id": "mgr_b", "decision": "approve"}] and rid in approved_ids(), str(oa))

            # 6. пошук і картка для нового працівника
            go(f"page=kb&user=w_new&q={Q_SEARCH}")
            idle()
            found = rid in pg.inner_text("body")
            shot("06_search_new_worker")
            ok("6. Новий працівник знаходить затверджену картку", found)
            go(f"page=kb&tab=history&user=w_new&record={rid}", "QR-код")
            shot("07_card_qr_history")
            ok("7. Картка, історія версій і QR-код", "чинну версію" in pg.inner_text("body"))

            # 8. помічник
            go(f"page=ask&user=w_new&q={Q_ASK}&auto=1")
            if a.live:
                pg.get_by_text("Джерела (затверджені записи)").first.wait_for(timeout=600000)
                idle()
                t8 = page_text()
                shot("08_assistant")
                ev = q("SELECT details FROM audit_log WHERE action='ask_assistant' AND actor_id='w_new' "
                       "ORDER BY event_id DESC LIMIT 1")
                cited = json.loads(ev[0]["details"])["cited"] if ev else []
                ok("8. Помічник (жива локальна модель): посилання на нову затверджену картку",
                   rid in cited and set(cited) <= approved_ids() and "Режим без живої моделі" not in t8, f"cited={cited}")
            else:
                pg.get_by_text("Знайдені затверджені джерела").first.wait_for(timeout=60000)
                t8 = page_text()
                shot("08_assistant")
                found = re.findall(r"KG-[0-9a-f]+", t8.split("Знайдені затверджені джерела")[1].split("\n")[0])
                ok("8. Помічник без живої моделі: режим позначено, лише затверджені джерела, нова картка серед них",
                   "Режим без живої моделі" in t8 and "Джерела (затверджені записи)" not in t8 and rid in found
                   and set(found) <= approved_ids(), f"found={found}")
            go(f"page=ask&user=w_new&q={Q_BROAD}&auto=1")
            if a.live:
                pg.get_by_text("Джерела (затверджені записи)").first.wait_for(timeout=600000)
                idle()
                ev = q("SELECT details FROM audit_log WHERE action='ask_assistant' AND actor_id='w_new' "
                       "ORDER BY event_id DESC LIMIT 1")
                d8b = json.loads(ev[0]["details"]) if ev else {}
                cited_b = d8b.get("cited", [])
                ok("8b. Стійкість (початкове загальне запитання): лише дійсні посилання на затверджені записи або відмова",
                   d8b.get("question") == Q_BROAD and set(cited_b) <= approved_ids()
                   and (d8b.get("abstained") or (cited_b and not d8b.get("unsupported_references"))),
                   f"cited={cited_b} new_card_cited={rid in cited_b} abstained={d8b.get('abstained')} "
                   f"reason={d8b.get('abstain_reason')}")
            else:
                pg.get_by_text("Знайдені затверджені джерела").first.wait_for(timeout=60000)
                fb = re.findall(r"KG-[0-9a-f]+", page_text().split("Знайдені затверджені джерела")[1].split("\n")[0])
                ok("8b. Стійкість (початкове загальне запитання): лише затверджені джерела", fb and set(fb) <= approved_ids(),
                   f"found={fb} new_card_found={rid in fb}")
            go(f"page=ask&user=w_new&q={Q_NONE}&auto=1")
            if a.live:
                pg.get_by_text("Джерела (затверджені записи)").first.wait_for(timeout=600000)
                idle()
            else:
                time.sleep(2)
            t8b = page_text()
            if a.live:   # у живому режимі підпис "Знайдено пошуком" перелічує кандидатів; посилань (джерел) бути не має
                ev = q("SELECT details FROM audit_log WHERE action='ask_assistant' AND actor_id='w_new' "
                       "ORDER BY event_id DESC LIMIT 1")
                d8 = json.loads(ev[0]["details"]) if ev else {}
                ok("8a. Помічник відмовляє, коли затверджених знань немає", "Недостатньо затверджених знань" in t8b
                   and "Джерела (затверджені записи): немає" in t8b and d8.get("abstained") is True
                   and d8.get("cited") == [] and d8.get("question") == Q_NONE, str(d8)[:120])
            else:
                ok("8a. Помічник відмовляє, коли затверджених знань немає", "Недостатньо затверджених знань" in t8b
                   and rid not in t8b)

            # 9. управлінська аналітика
            go("page=analytics&tab=overview&user=mgr_b", "Критичних знань")
            t9 = pg.inner_text("body")
            shot("09_analytics_overview")
            ok("9. Аналітика: знання про гідравліку преса перевірене і затверджене",
               re.search(r"Перевірено і затверджено\s*3", t9) is not None)
            expect = {"knowledge": ("Калькулятор для одного знання", "83,3"),
                      "processes": ("Потреба в трансформації", "першочерговий"),
                      "portfolio": ("Обрано заходів: 3, використано 40 год", "25,2 в. п."),
                      "effectiveness": ("Межі за неповних даних", "58,9 %"),
                      "economics": ("Вихідні припущення дисертації", "454,4"),
                      "decision": ("Крок 4:", "сценарій \"базовий умовний\"")}
            for tab, (w1, w2) in expect.items():
                go(f"page=analytics&tab={tab}&user=mgr_b")
                idle()
                shot(f"10_analytics_{tab}")
                tt = page_text()
                ok(f"10. Аналітика, вкладка {tab}: очікувані елементи і еталонні значення", w1 in tt and w2 in tt,
                   f"{w1!r} {w2!r}")
            go("page=analytics&tab=overview&user=w_new")
            ok("10a. Працівникові аналітика недоступна", "доступна керівнику і координатору" in page_text())

            # 11. деактивація носія і ризик утрати
            go("page=manager&tab=continuity&user=coord_b", "Безперервність")
            pg.get_by_text("Деактивувати обліковий запис працівника").click()
            time.sleep(1)
            pg.get_by_role("combobox").last.click()
            pg.get_by_role("option", name=re.compile("Петро Коваль")).click()
            time.sleep(1)
            pg.get_by_role("button", name="Деактивувати").click()
            pg.get_by_text("деактивовано").first.wait_for(timeout=60000)
            go("page=analytics&tab=overview&user=mgr_b", "Критичних знань")
            t11 = pg.inner_text("body")
            shot("11_after_holder_left")
            ok("11. Після вибуття носія знання про гідравліку стало дефіцитом, картка доступна",
               re.search(r"Без носія \(дефіцит\)\s*2", t11) is not None)
            go(f"page=kb&tab=history&user=w_new&record={rid}", "QR-код")
            ok("11a. Затверджена картка доступна після деактивації автора", "обліковий запис деактивовано" in pg.inner_text("body"))

            # 12. повна резервна копія і відновлення медіафайлів через інтерфейс (лише тимчасова одноразова база)
            import hashlib
            media = sorted(p for p in (work / "media_uploads").rglob("*") if p.is_file())
            sums = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in media}
            go("page=manager&tab=backup&user=coord_b", "Цілісність поточної бази")
            pg.get_by_role("button", name="Створити повну резервну копію (база і медіафайли)").click()
            pg.get_by_text("Повну копію створено").first.wait_for(timeout=60000)
            shot("12_backup")
            ok("12. Повна резервна копія (база і медіафайли) з перевіркою цілісності",
               "цілісність бази: в порядку" in page_text() and len(list((work / "backups").glob("*.zip"))) == 1,
               f"media files={len(media)}")
            for p_ in media:
                p_.unlink()                                        # імітація втрати медіафайлів у тимчасовій теці
            go("page=manager&tab=backup&user=coord_b", "Цілісність поточної бази")
            btn = pg.get_by_role("button", name="Відновити з повної копії")
            ok("12a. Відновлення без підтвердження недоступне", btn.is_disabled())
            pg.get_by_text("Підтверджую: поточну базу і змінені файли буде замінено").click()
            time.sleep(1)
            pg.get_by_role("button", name="Відновити з повної копії").click()
            pg.get_by_text("Відновлено з").first.wait_for(timeout=60000)
            idle()
            shot("12b_restore")
            restored = all(p_.exists() and hashlib.sha256(p_.read_bytes()).hexdigest() == h for p_, h in sums.items())
            prev = list(work.glob("before_restore_*"))
            ok("12b. Відновлення з повної копії: медіафайли повернуто (SHA-256), попередній стан збережено",
               bool(media) and restored and len(prev) == 1 and "цілісність бази: в порядку" in page_text()
               and q("SELECT COUNT(*) n FROM audit_log WHERE action='restore_full'")[0]["n"] == 1,
               f"restored={sum(p_.exists() for p_ in media)}/{len(media)}")
            go(f"page=kb&tab=history&user=w_new&record={rid}", "QR-код")
            ok("12c. Після відновлення затверджена картка доступна", "чинну версію" in page_text())

            # 13. архівований запис не використовується (архівування - дією координатора через ядро: у інтерфейсі
            #     окремої кнопки немає; перевірки - у браузері)
            cnc = q("SELECT record_id FROM records WHERE title LIKE 'Налагодження верстата з ЧПК%'")[0]["record_id"]
            go(f"page=kb&user=w_new&q={Q_CNC}")
            idle()
            found_before = cnc in page_text()
            go("page=analytics&tab=overview&user=mgr_b", "Критичних знань")
            v_before = re.search(r"Перевірено і затверджено\s*(\d+)", page_text())
            arch = ManagedKnowledgeGuardian(db)
            arch.archive("coord_b", cnc)
            try:
                arch.publish("w_new", cnc)
                republished = True
            except Exception:  # noqa: BLE001
                republished = False
            arch.conn.close()
            go(f"page=kb&user=w_new&q={Q_CNC}")
            idle()
            t13 = page_text()
            go(f"page=kb&tab=history&user=w_new&record={cnc}")
            t13b = page_text()
            go("page=analytics&tab=overview&user=mgr_b", "Критичних знань")
            v_after = re.search(r"Перевірено і затверджено\s*(\d+)", page_text())
            shot("13_archived_not_counted")
            st13 = q("SELECT state FROM records WHERE record_id=?", cnc)[0]["state"]
            ok("13. Архівований запис: немає в пошуку й історії, не рахується перевіреним, повторна публікація заблокована",
               found_before and cnc not in t13 and cnc not in t13b and not republished and st13 == "archived"
               and v_before and v_after and int(v_after.group(1)) == int(v_before.group(1)) - 1,
               f"verified {v_before.group(1) if v_before else '?'} -> {v_after.group(1) if v_after else '?'}")
            br.close()
    finally:
        proc.terminate()
        proc.wait(timeout=30)
    out = {"mode": "live local models" if a.live else "recorded model output (voice) + no-live assistant",
           "steps": steps, "passed": sum(s["ok"] for s in steps), "total": len(steps),
           "all_ok": bool(steps) and all(s["ok"] for s in steps)}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0 if steps and all(s["ok"] for s in steps) else 1)


if __name__ == "__main__":
    main()
