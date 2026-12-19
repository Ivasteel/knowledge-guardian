# -*- coding: utf-8 -*-
"""Знімки інтерфейсу версії 1.1 для трьох екранів: MacBook (1512x982), презентація (1920x1080), iPhone (390x844).

Запуск (після source ./runtime_env.sh):
  "$KG_VENV/bin/python" -I tools/design_shots.py --out screenshots/v11_design [--port 8651]
Працює на тимчасовій одноразовій базі демонстрації (без живих моделей, записаний вихід позначено в інтерфейсі).
Робочий процес: фіксація досвіду через інтерфейс -> фахова перевірка і затвердження (через ядро, від імені змодельованих
ролей) -> база знань. На кожному етапі знімаються відповідні сторінки. Код виходу 1, якщо на будь-якій сторінці
є виняток Streamlit або сторінка не відобразилася.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
VIEWPORTS = {
    "macbook_1512x982": {"viewport": {"width": 1512, "height": 982}, "device_scale_factor": 2},
    "presentation_1920x1080": {"viewport": {"width": 1920, "height": 1080}, "device_scale_factor": 1},
    "iphone_390x844": {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 2, "is_mobile": True,
                       "has_touch": True},
}


def free(p):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", p)) != 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", type=int, default=8651)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if not free(a.port):
        sys.exit(f"port {a.port} busy")
    tmp = Path(tempfile.mkdtemp(prefix="kg_shots_"))
    work = tmp / "state_defence"
    subprocess.run([sys.executable, "-I", str(ROOT / "demo" / "seed_defence.py")], check=True, capture_output=True,
                   env=dict(os.environ, KG_DEFENCE_STATE=str(work)))
    db = work / "kg_defence.sqlite"
    env = dict(os.environ, KG_DB=str(db), KG_DEMO="1", KG_DEFENCE="1", KG_APPROVAL_MODE="owner", KG_LIVE_MODELS="0",
               KG_MEDIA_DIR=str(work / "media_uploads"), KG_RUN_DIR=str(work))
    proc = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "app" / "streamlit_app.py"),
                             "--server.address", "127.0.0.1", "--server.port", str(a.port), "--server.headless", "true",
                             "--browser.gatherUsageStats", "false", "--client.toolbarMode", "viewer"],
                            cwd=str(ROOT), env=env, stdout=open(tmp / "streamlit.log", "w"), stderr=subprocess.STDOUT)
    results = []
    try:
        for _ in range(80):
            if not free(a.port):
                break
            time.sleep(0.5)
        from playwright.sync_api import sync_playwright
        from kg.management import ManagedKnowledgeGuardian
        from kg.workflow import CHECKLIST
        with sync_playwright() as p:
            br = p.chromium.launch()
            # окремий контекст браузера для кожного знімка: великі знімки кількох контекстів одночасно зупиняли браузер

            def idle(pg):
                time.sleep(1.0)
                pg.wait_for_function("() => !document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=60000)
                time.sleep(1.2)

            def shoot(name, q, only=None):
                for vk, opts in VIEWPORTS.items():
                    if only and vk not in only:
                        continue
                    c = br.new_context(**opts)
                    pg = c.new_page()
                    pg.set_default_timeout(60000)
                    try:
                        pg.goto(f"http://localhost:{a.port}/?{q}", wait_until="domcontentloaded", timeout=60000)
                        pg.wait_for_selector('[data-testid="stAppViewContainer"]', timeout=60000)
                        try:
                            pg.get_by_text("Knowledge Guardian").first.wait_for(timeout=30000)
                        except Exception:  # noqa: BLE001
                            pass
                        idle(pg)
                        time.sleep(1.5)                       # графіки відмальовуються після завершення сценарію
                        save(name, vk, pg)
                    except Exception as e:  # noqa: BLE001 - фіксується як невдалий знімок, а не зависання
                        results.append({"shot": f"{vk}/{name}.png", "ok": False, "error": type(e).__name__})
                    finally:
                        c.close()

            def save(name, vk, pg):
                (out / vk).mkdir(exist_ok=True)
                # Streamlit прокручує внутрішній контейнер: вікно тимчасово розширюється до повної висоти вмісту
                vp = dict(pg.viewport_size)
                h = pg.evaluate("() => Math.max(...[...document.querySelectorAll('[data-testid=stMain], "
                                "[data-testid=stAppViewContainer], section.main')].map(e => e.scrollHeight), "
                                "document.body.scrollHeight)")
                pg.set_viewport_size({"width": vp["width"], "height": min(max(h + 40, vp["height"]), 6500)})
                time.sleep(0.8)
                h2 = pg.evaluate("() => Math.max(...[...document.querySelectorAll('[data-testid=stMain], "
                                 "[data-testid=stAppViewContainer], section.main')].map(e => e.scrollHeight), "
                                 "document.body.scrollHeight)")
                if h2 > h:
                    pg.set_viewport_size({"width": vp["width"], "height": min(h2 + 40, 6500)})
                    time.sleep(0.6)
                pg.screenshot(path=str(out / vk / f"{name}.png"), full_page=True, timeout=60000)
                pg.set_viewport_size(vp)
                exc = pg.locator('[data-testid="stException"]').count()
                text = pg.inner_text("body")
                results.append({"shot": f"{vk}/{name}.png", "ok": exc == 0 and "Knowledge Guardian" in text,
                                "exceptions": exc})

            # етап 1: вихідний стан
            shoot("01_home_manager", "page=home&user=mgr_b")
            shoot("02_analytics_overview", "page=analytics&tab=overview&user=mgr_b")
            shoot("03_analytics_processes", "page=analytics&tab=processes&user=mgr_b")
            shoot("04_analytics_portfolio", "page=analytics&tab=portfolio&user=mgr_b")
            shoot("05_analytics_effectiveness", "page=analytics&tab=effectiveness&user=mgr_b")
            shoot("06_analytics_economics", "page=analytics&tab=economics&user=mgr_b")
            shoot("07_analytics_decision", "page=analytics&tab=decision&user=mgr_b")
            shoot("08_defence_demo", "page=demo&user=mgr_b")
            shoot("09_capture_form", "page=record&user=w_press")
            # етап 2: фіксація досвіду через інтерфейс (записаний вихід моделей, позначено на сторінці)
            c = br.new_context(**VIEWPORTS["macbook_1512x982"])
            pg = c.new_page()
            pg.set_default_timeout(60000)
            pg.goto(f"http://localhost:{a.port}/?page=record&user=w_press")
            pg.get_by_text("Розкажіть своїми словами").first.wait_for(timeout=60000)
            pg.get_by_text("Використати підготовлений синтетичний запис").click()
            pg.get_by_role("button", name="Надіслати").click()
            pg.get_by_text("передано фахівцю з перевірки").first.wait_for(timeout=120000)
            idle(pg)
            save("10_capture_result", "macbook_1512x982", pg)
            c.close()
            kg = ManagedKnowledgeGuardian(db)
            rid = kg.conn.execute("SELECT record_id FROM records WHERE state='review' ORDER BY created_at DESC").fetchone()[0]
            kg.conn.close()
            shoot("11_ai_draft_flags", f"page=manager&tab=draft&user=rev_b&record={rid}")
            shoot("12_expert_review", f"page=manager&tab=review&user=rev_b&record={rid}")
            # етап 3: фахова перевірка (ядро, від імені змодельованого фахівця) -> затвердження власником
            kg = ManagedKnowledgeGuardian(db)
            kg.review("rev_b", rid, {k: "так" for k in CHECKLIST}, "Перевірено (демонстрація)",
                      verified_cause="Підсмоктування повітря через ослаблений хомут на всмоктувальній лінії",
                      safety="Перед роботами зупинити прес, скинути тиск і заблокувати пуск")
            kg.conn.close()
            shoot("13_owner_approval", f"page=manager&tab=approval&user=mgr_b&record={rid}")
            kg = ManagedKnowledgeGuardian(db)
            kg.owner_approve("mgr_b", rid, True, "Затверджено (демонстрація)")
            kg.conn.close()
            # етап 4: база знань і картка
            shoot("14_knowledge_base", "page=kb&user=w_new&q=прес падає тиск олива спінена")
            shoot("15_knowledge_card", f"page=kb&tab=history&user=w_new&record={rid}")
            shoot("16_home_employee", "page=home&user=w_new")
            shoot("17_analytics_after_approval", "page=analytics&tab=overview&user=mgr_b", only={"macbook_1512x982"})
            br.close()
    finally:
        proc.terminate()
        proc.wait(timeout=30)
        shutil.rmtree(tmp, ignore_errors=True)
    ok = bool(results) and all(r["ok"] for r in results)
    print(json.dumps({"shots": len(results), "ok": ok, "failed": [r for r in results if not r["ok"]]},
                     ensure_ascii=False, indent=1))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
