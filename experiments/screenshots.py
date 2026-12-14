"""Genuine screenshots of the running Streamlit app (Playwright Chromium, light theme).

Part 1 (desktop, 1400 px): the UI on a COPY of <eval run>/app_state/kg.sqlite, i.e. evaluation
outputs (the original database stays untouched); no generative model is loaded (e5 for search).
Part 2 (demo database, live local models): the employee-to-manager cycle, including mobile
viewport screens (390 x 844, device scale factor 2). The microphone is exercised in Chromium
with a fake capture device fed by a synthetic TTS file (secure context: localhost).

Writes screenshots/*.png, screenshots/INDEX.md and screenshots/ui_check.json (page errors)."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
KG_ROOT = HERE.parent
DESKTOP = {"width": 1400, "height": 1000}
MOBILE = {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def latest_eval_run():
    runs = sorted(p for p in (KG_ROOT / "results").glob("run_*") if (p / "app_state" / "kg.sqlite").exists())
    return runs[-1] if runs else None


class App:
    def __init__(self, env_extra, log_path):
        self.port = free_port()
        env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", **env_extra)
        self.log = open(log_path, "w")
        self.proc = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(KG_ROOT / "app" / "streamlit_app.py"),
                                      "--server.headless", "true", "--server.port", str(self.port),
                                      "--browser.gatherUsageStats", "false", "--theme.base", "light", "--theme.primaryColor", "#333333",
                                      "--server.fileWatcherType", "none", "--client.toolbarMode", "viewer"],
                                     cwd=str(KG_ROOT), env=env, stdout=self.log, stderr=subprocess.STDOUT)
        self.base = f"http://localhost:{self.port}/"
        for _ in range(120):
            try:
                urllib.request.urlopen(self.base + "_stcore/health", timeout=2)
                break
            except Exception:  # noqa: BLE001
                time.sleep(1)

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.log.close()


def settle(page, timeout=300000):
    page.wait_for_selector(".kg-head", timeout=180000)
    try:
        page.wait_for_function("() => !document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=timeout)
    except Exception:  # noqa: BLE001
        pass
    time.sleep(1.5)


def shoot(page, path, mobile=False):
    if not mobile:
        h = page.evaluate("() => { const c = document.querySelector('[data-testid=\"stMainBlockContainer\"]') || document.body;"
                          " return Math.ceil(c.getBoundingClientRect().height) + 140; }")
        page.set_viewport_size({"width": DESKTOP["width"], "height": max(900, min(int(h), 3200))})
        time.sleep(1.2)
    page.screenshot(path=str(path), full_page=True)
    return page.locator('[data-testid="stException"]').count()


def eval_ids(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    q = lambda sql, *a: c.execute(sql, a).fetchone()  # noqa: E731
    mgr = q("SELECT user_id FROM users WHERE role='manager' ORDER BY user_id")["user_id"]
    coord = q("SELECT user_id FROM users WHERE role='coordinator'")["user_id"]
    pend = q("SELECT record_id, department FROM records WHERE state IN ('review','revision') ORDER BY created_at")
    rev = q("SELECT user_id FROM users WHERE role='reviewer' AND department=?", pend["department"])["user_id"] if pend else \
        q("SELECT user_id FROM users WHERE role='reviewer'")["user_id"]
    mgr_p = q("SELECT user_id FROM users WHERE role='manager' AND department=?", pend["department"])["user_id"] if pend else mgr
    vrec = q("SELECT record_id, department FROM records WHERE current_version > 1 AND kind='incident_card' "
             "ORDER BY latest_version DESC, record_id")
    mgr_v = q("SELECT user_id FROM users WHERE role='manager' AND department=?", vrec["department"])
    emp_v = q("SELECT user_id FROM users WHERE role='employee' AND active=1 AND department=?", vrec["department"])
    emp_task = q("SELECT assignee FROM documentation_tasks t JOIN users u ON u.user_id=t.assignee "
                 "WHERE t.status='assigned' AND u.role='employee' AND u.active=1")
    draft = q("SELECT record_id FROM records WHERE kind='incident_card' AND record_id IN "
              "(SELECT record_id FROM record_versions WHERE version=1 AND flags_json LIKE '%\"support\"%') ORDER BY record_id")
    media = q("SELECT media_id FROM media_files WHERE kind='video' ORDER BY media_id")
    c.close()
    return {"mgr": mgr_p, "coord": coord, "rev": rev, "vrec": vrec["record_id"], "mgr_v": mgr_v["user_id"] if mgr_v else mgr,
            "emp_v": emp_v["user_id"] if emp_v else coord, "emp_task": emp_task["assignee"] if emp_task else coord,
            "draft": draft["record_id"] if draft else None, "media": media["media_id"] if media else None,
            "emp_dept": vrec["department"]}


def eval_part(run, shots, made, check):
    from playwright.sync_api import sync_playwright
    ui_db = run / "app_state" / "kg_ui_copy.sqlite"
    shutil.copy(run / "app_state" / "kg.sqlite", ui_db)
    ids = eval_ids(ui_db)
    answers = [json.loads(l) for l in open(run / "E_assistant" / "answers.jsonl", encoding="utf-8")] \
        if (run / "E_assistant" / "answers.jsonl").exists() else []
    good = next((a for a in answers if not a["result"]["abstained"] and a["result"]["cited"]
                 and a["task"]["scenario"] in ("docker", "git_merge", "etl")), answers[0] if answers else None)
    app = App({"KG_DB": str(ui_db), "KG_RUN_DIR": str(run), "KG_LIVE_MODELS": "0"}, run / "app_state" / "streamlit_screenshots.log")
    screens = [
        ("01_home_desktop", {"page": "home", "user": ids["emp_v"]}, "Головна сторінка: п'ять основних розділів"),
        ("02_manager_dashboard", {"page": "manager", "tab": "dashboard", "user": ids["mgr"]},
         "Кабінет керівника: доручення, записи на перевірці, прогалини знань, рекомендації і заходи"),
        ("03_task_assignment", {"page": "manager", "tab": "tasks", "user": ids["mgr"]},
         "Доручення керівника на фіксацію досвіду і стан їх виконання"),
        ("04_employee_submission", {"page": "record", "user": ids["emp_task"], "subs": "1"},
         "Записати досвід: текст, голос з мікрофона або файл з телефону; останні подання тексту, голосу і відео"),
        ("05_ai_structuring_flags", {"page": "manager", "tab": "draft", "user": ids["rev"], "record": ids["draft"]},
         "Проєкт картки від локальної моделі: позначка ШІ, факти, причини зі ступенем певності, відсутні відомості, непідтверджені висновки"),
        ("06_review_approval", {"page": "manager", "tab": "review", "user": ids["rev"]},
         "Перевірка і затвердження фахівцем за контрольним переліком Д.6; публікація без перевірки блокується"),
        ("07_search_filters", {"page": "kb", "tab": "search", "user": ids["emp_v"], "mode": "hybrid",
                               "q": "що робити, якщо після змін сервіс перестав працювати", "dep": ids["emp_dept"]},
         "База знань: пошук природною мовою з фільтрами підрозділу, проєкту, обладнання, технології і автора"),
        ("08_assistant_sources", {"page": "ask", "user": ids["emp_v"], **({"task": good["task"]["task_id"]} if good else {})},
         "Запитати ШІ: відповідь лише на підставі затверджених записів з посиланнями (записано в експерименті E)"),
        ("09_video_materials", {"page": "video", "user": ids["coord"], **({"media": ids["media"]} if ids["media"] else {})},
         "Додати відео: ключові кадри етапів, попередній перегляд слайда, фрагменти і контрольний перелік"),
        ("10_recommendations_decision", {"page": "manager", "tab": "recs", "user": ids["mgr"]},
         "Рекомендації щодо вдосконалення з посиланнями на картки і рішення керівника"),
        ("11_history_versions_qr", {"page": "kb", "tab": "history", "user": ids["mgr_v"], "record": ids["vrec"]},
         "Картка, історія версій і QR-код, що відкриває чинну версію"),
        ("12_continuity_deactivation", {"page": "manager", "tab": "continuity", "user": ids["mgr"]},
         "Безперервність знань: записи деактивованого автора лишаються доступними"),
    ]
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport=DESKTOP, color_scheme="light", locale="uk-UA")
            for name, params, caption in screens:
                params = {k: v for k, v in params.items() if v}
                page.set_viewport_size(DESKTOP)
                page.goto(app.base + "?" + urlencode(params), wait_until="networkidle", timeout=180000)
                settle(page)
                err = shoot(page, shots / f"{name}.png")
                check[name] = {"errors": err, "source": "eval", "params": params}
                made.append((name, caption, "оцінювальний прогін " + run.name + " (копія бази)", params))
                print("screenshot", name, "errors", err, flush=True)
            browser.close()
    finally:
        app.stop()


def demo_part(shots, made, check):
    from playwright.sync_api import sync_playwright
    demo_db = KG_ROOT / "demo" / "state" / "kg_demo.sqlite"
    voice = KG_ROOT / "demo" / "state" / "media" / "demo_voice_DEV-FOOD-01.wav"
    fake = KG_ROOT / "demo" / "state" / "media" / "fake_mic_48k.wav"
    subprocess.run(["/opt/homebrew/bin/ffmpeg", "-y", "-loglevel", "error", "-i", str(voice), "-ar", "48000", "-ac", "1",
                    "-c:a", "pcm_s16le", str(fake)], check=True)
    app = App({"KG_DB": str(demo_db), "KG_DEMO": "1", "KG_LIVE_MODELS": "1", "KG_RUN_DIR": str(demo_db.parent),
               "KG_MEDIA_DIR": str(demo_db.parent / "media_uploads")}, demo_db.parent / "streamlit_demo_screenshots.log")
    u = lambda **q: app.base + "?" + urlencode(q)  # noqa: E731
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                              f"--use-file-for-fake-audio-capture={fake}%noloop"])
            mctx = browser.new_context(color_scheme="light", locale="uk-UA", permissions=["microphone"], **MOBILE)
            m = mctx.new_page()
            m.goto(u(page="home", user="u55"), wait_until="networkidle", timeout=180000)
            settle(m)
            check["m1_home_mobile"] = {"errors": shoot(m, shots / "m1_home_mobile.png", mobile=True), "source": "demo"}
            made.append(("m1_home_mobile", "Головна на смартфоні (390 x 844): записати досвід і чотири розділи",
                         "демонстраційна база", {"page": "home", "user": "u55"}))
            m.goto(u(page="record", user="u55"), wait_until="networkidle", timeout=180000)
            settle(m)
            rec_ok, how = False, "microphone"
            try:
                m.locator('[data-testid="stAudioInput"] button').first.click()
                time.sleep(38)
                m.locator('[data-testid="stAudioInput"] button').first.click()
                time.sleep(3)
                rec_ok = m.locator('[data-testid="stAudioInput"] audio, [data-testid="stAudioInput"] [data-testid*="Waveform"], '
                                   '[data-testid="stAudioInput"] canvas').count() > 0
            except Exception as e:  # noqa: BLE001
                check["m2_microphone_error"] = repr(e)
            if not rec_ok:
                how = "file upload"
                m.locator('[data-testid="stFileUploader"] input[type="file"]').set_input_files(str(voice))
                time.sleep(3)
            check["m2_voice_record_mobile"] = {"errors": shoot(m, shots / "m2_voice_record_mobile.png", mobile=True),
                                               "source": "demo", "input": how}
            made.append(("m2_voice_record_mobile", "Записати досвід голосом на смартфоні: " +
                         ("запис з мікрофона браузера (Chromium з тестовим пристроєм, що відтворює синтетичний файл TTS)"
                          if how == "microphone" else "завантаження аудіофайлу з телефону"),
                         "демонстраційна база", {"page": "record", "user": "u55"}))
            m.get_by_role("button", name="Надіслати").click()
            m.wait_for_selector("text=передано фахівцю з перевірки", timeout=900000)
            time.sleep(1.5)
            check["m3_voice_processed_mobile"] = {"errors": shoot(m, shots / "m3_voice_processed_mobile.png", mobile=True),
                                                  "source": "demo", "input": how}
            made.append(("m3_voice_processed_mobile", "Після надсилання: розшифровка whisper і проєкт картки, переданий фахівцю "
                         "з перевірки (до затвердження недоступний іншим)", "демонстраційна база (живі локальні моделі)",
                         {"page": "record", "user": "u55"}))
            con = sqlite3.connect(demo_db)
            rid = con.execute("SELECT record_id FROM records WHERE state='review' ORDER BY created_at DESC").fetchone()[0]
            dept = con.execute("SELECT department FROM records WHERE record_id=?", (rid,)).fetchone()[0]
            rev = con.execute("SELECT user_id FROM users WHERE role='reviewer' AND department=?", (dept,)).fetchone()[0]
            mgr = con.execute("SELECT user_id FROM users WHERE role='manager' AND department=?", (dept,)).fetchone()[0]
            con.close()
            dctx = browser.new_context(color_scheme="light", locale="uk-UA", viewport=DESKTOP)
            d = dctx.new_page()
            d.goto(u(page="manager", tab="draft", user=rev, record=rid), wait_until="networkidle", timeout=180000)
            settle(d)
            check["d1_demo_ai_draft_flags"] = {"errors": shoot(d, shots / "d1_demo_ai_draft_flags.png"), "source": "demo"}
            made.append(("d1_demo_ai_draft_flags", "Демонстрація: проєкт картки з голосового запису, підготовлений локальною "
                         "моделлю, з позначками відсутніх відомостей", "демонстраційна база (жива локальна модель)",
                         {"page": "manager", "tab": "draft", "user": rev}))
            d.set_viewport_size(DESKTOP)
            d.goto(u(page="manager", tab="review", user=rev, record=rid), wait_until="networkidle", timeout=180000)
            settle(d)
            d.get_by_role("button", name="Ухвалити рішення").click()
            d.wait_for_selector("text=Рішення: approve", timeout=120000)
            time.sleep(1)
            check["d2_demo_review_approved"] = {"errors": shoot(d, shots / "d2_demo_review_approved.png"), "source": "demo"}
            made.append(("d2_demo_review_approved", "Демонстрація: фахівець з перевірки затверджує проєкт картки",
                         "демонстраційна база", {"page": "manager", "tab": "review", "user": rev}))
            m.goto(u(page="kb", tab="search", user="u59", q="металодетектор бракує пачки після переналагодження"),
                   wait_until="networkidle", timeout=180000)
            settle(m)
            check["m4_search_mobile"] = {"errors": shoot(m, shots / "m4_search_mobile.png", mobile=True), "source": "demo"}
            made.append(("m4_search_mobile", "База знань на смартфоні: інший працівник знаходить щойно затверджений досвід",
                         "демонстраційна база", {"page": "kb", "user": "u59"}))
            m.goto(u(page="ask", user="u59", q="Після переналагодження лінії на новий продукт металодетектор почав "
                     "бракувати багато пачок. Що робити?", auto="1"), wait_until="networkidle", timeout=180000)
            m.wait_for_selector("text=Джерела (затверджені записи)", timeout=900000)
            settle(m)
            check["m5_assistant_mobile"] = {"errors": shoot(m, shots / "m5_assistant_mobile.png", mobile=True), "source": "demo"}
            made.append(("m5_assistant_mobile", "Запитати ШІ на смартфоні: відповідь локальної моделі з посиланнями на "
                         "затверджені записи", "демонстраційна база (жива локальна модель)", {"page": "ask", "user": "u59"}))
            d.set_viewport_size(DESKTOP)
            d.goto(u(page="manager", tab="recs", user=mgr), wait_until="networkidle", timeout=180000)
            settle(d)
            btns = d.get_by_role("button", name="Прийняти як захід")
            if btns.count():
                btns.first.click()
                time.sleep(3)
                settle(d)
            check["d3_demo_manager_decision"] = {"errors": shoot(d, shots / "d3_demo_manager_decision.png"), "source": "demo"}
            made.append(("d3_demo_manager_decision", "Демонстрація: керівник приймає рекомендацію як захід із вдосконалення",
                         "демонстраційна база", {"page": "manager", "tab": "recs", "user": mgr}))
            browser.close()
    finally:
        app.stop()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--skip-demo", action="store_true")
    ap.add_argument("--skip-eval", action="store_true")
    args = ap.parse_args()
    run = Path(args.run) if args.run else latest_eval_run()
    shots = Path(args.out) if args.out else KG_ROOT / "screenshots"
    shots.mkdir(parents=True, exist_ok=True)
    made, check = [], {}
    if run is not None and not args.skip_eval:
        eval_part(run, shots, made, check)
    if not args.skip_demo and (KG_ROOT / "demo" / "state" / "kg_demo.sqlite").exists():
        demo_part(shots, made, check)
    old = {}
    idx = shots / "INDEX.md"
    lines = ["# Знімки екрана дослідницького прототипу Knowledge Guardian", "",
             "Усі знімки зроблено автоматично з працюючого застосунку Streamlit (Playwright Chromium, світла тема). "
             "Дані синтетичні, ролі змодельовано, людей до експериментів не залучали. Знімки з позначкою "
             "\"оцінювальний прогін\" показують копію бази даних після оцінювального прогону; знімки з позначкою "
             "\"демонстраційна база\" показують окрему демонстраційну базу (розробницький набір і демонстраційні дії), "
             "а не результати оцінювання. Мобільні знімки (m*) мають розмір вікна 390 x 844 і масштаб 2.", ""]
    for name, caption, source, params in made:
        lines.append(f"- `{name}.png`: {caption}. Джерело: {source}. Параметри: `{urlencode(params)}`.")
    for f in sorted(shots.glob("media_slide_preview_*.png")):
        lines.append(f"- `{f.name}`: попередній перегляд навчального слайда з ключового кадру синтетичного відео, тексту "
                     "кроку і контрольного переліку (складено Pillow, не рендер PowerPoint). Джерело: оцінювальний прогін.")
    idx.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (shots / "ui_check.json").write_text(json.dumps(check | old, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(check, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
