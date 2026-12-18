# -*- coding: utf-8 -*-
"""Перевірка інтерфейсу через справжній браузер (Playwright): кожна сторінка і вкладка під потрібною роллю.

Запуск (після source ./runtime_env.sh):
  "$KG_VENV/bin/python" -I tools/ui_smoke.py --db <копія_бази.sqlite> [--port 8611] [--live] [--shots <тека>] [--pages <набір>]
Застосунок запускається на КОПІЇ бази в тимчасовій теці (вихідна база не змінюється). Помилкою вважається
виняток Streamlit (stException) або повідомлення "Traceback" на сторінці. Набори сторінок: v10 (сторінки
дослідницької версії) і v11 (додані сторінки версії 1.1). Повертає код 1, якщо є помилки.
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

V10 = [
    ("home", None, "u55"), ("profile", None, "u55"), ("mytasks", None, "u55"), ("record", None, "u55"),
    ("video", None, "u55"), ("kb", "search", "u59"), ("kb", "history", "u59"), ("ask", None, "u59"),
    ("manager", "dashboard", "mgr04"), ("manager", "tasks", "mgr04"), ("manager", "review", "rev04"),
    ("manager", "draft", "rev04"), ("manager", "recs", "mgr04"), ("manager", "continuity", "mgr04"),
    ("manager", "audit", "mgr04"), ("manager", "review", "u59"), ("manager", "dashboard", "u59"),
]
V11 = [
    ("analytics", "overview", "mgr04"), ("analytics", "knowledge", "mgr04"), ("analytics", "processes", "mgr04"),
    ("analytics", "portfolio", "mgr04"), ("analytics", "effectiveness", "mgr04"), ("analytics", "economics", "mgr04"),
    ("analytics", "decision", "mgr04"), ("analytics", "overview", "coord"), ("analytics", "overview", "u59"),
    ("manager", "approval", "mgr04"), ("manager", "lifecycle", "mgr04"), ("manager", "backup", "coord"),
    ("kb", "search", "u59"),
]
DEFENCE = [
    ("home", None, "w_press"), ("record", None, "w_press"), ("kb", "search", "w_new"), ("kb", "history", "w_new"),
    ("ask", None, "w_new"), ("manager", "dashboard", "mgr_b"), ("manager", "tasks", "mgr_b"),
    ("manager", "review", "rev_b"), ("manager", "draft", "rev_b"), ("manager", "approval", "mgr_b"),
    ("manager", "lifecycle", "mgr_b"), ("manager", "recs", "mgr_b"), ("manager", "continuity", "mgr_b"),
    ("manager", "audit", "coord_b"), ("manager", "backup", "coord_b"), ("manager", "approval", "rev_b"),
] + [("analytics", t, "mgr_b") for t in ("overview", "knowledge", "processes", "portfolio", "effectiveness",
                                         "economics", "decision")] + [("analytics", "overview", "w_new"),
                                                                       ("analytics", "overview", "coord_b")]


# очікуваний текст окремих сторінок (крім відсутності винятків): крок правил рішення за типових умов запуску -
# у дослідницькому стані умови "невідомо" (крок 1), у демонстрації для захисту - позначене припущення (крок 4)
EXPECT = {("analytics", "decision", "mgr04"): {"research": "Крок 1:"},
          ("analytics", "decision", "mgr_b"): {"defence": "Крок 4:"}}


def free_port(p):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", p)) != 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--port", type=int, default=8611)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--shots")
    ap.add_argument("--pages", default="v10,v11")
    ap.add_argument("--extra-env", default="{}")
    a = ap.parse_args()
    if not free_port(a.port):
        sys.exit(f"port {a.port} busy")
    tmp = Path(tempfile.mkdtemp(prefix="kg_ui_smoke_"))
    db = tmp / "kg.sqlite"
    shutil.copy2(a.db, db)
    env = dict(os.environ, KG_DB=str(db), KG_DEMO="1", KG_LIVE_MODELS="1" if a.live else "0",
               KG_MEDIA_DIR=str(tmp / "media_uploads"), KG_RUN_DIR=str(Path(a.db).parent))
    env.update(json.loads(a.extra_env))
    defence = env.get("KG_DEFENCE") == "1"
    proc = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "app" / "streamlit_app.py"),
                             "--server.address", "127.0.0.1", "--server.port", str(a.port), "--server.headless", "true",
                             "--browser.gatherUsageStats", "false", "--theme.base", "light", "--client.toolbarMode", "viewer"],
                            cwd=str(ROOT), env=env, stdout=open(tmp / "streamlit.log", "w"), stderr=subprocess.STDOUT)
    pages = (V10 if "v10" in a.pages else []) + (V11 if "v11" in a.pages else []) + (DEFENCE if "defence" in a.pages else [])
    results = []
    try:
        for _ in range(60):
            if not free_port(a.port):
                break
            time.sleep(0.5)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = p.chromium.launch()
            pg = br.new_page(viewport={"width": 1280, "height": 900})
            for page, tab, user in pages:
                url = f"http://localhost:{a.port}/?page={page}&user={user}" + (f"&tab={tab}" if tab else "")
                pg.goto(url)
                loaded, why = True, ""
                try:
                    pg.wait_for_selector('[data-testid="stAppViewContainer"]', timeout=30000)
                    pg.wait_for_function("() => !document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=60000)
                except Exception as e:  # noqa: BLE001 - тайм-аут завантаження є помилкою перевірки, а не пропуском
                    loaded, why = False, f"page did not finish loading: {type(e).__name__}"
                try:   # очікування шапки застосунку (холодний старт сервера); не знайдено за 30 с - помилка перевірки
                    pg.get_by_text("Knowledge Guardian").first.wait_for(timeout=30000)
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(1.5)
                exc = pg.locator('[data-testid="stException"]').count()
                text = pg.inner_text("body")
                rendered = "Knowledge Guardian" in text           # шапка застосунку відображена
                expect = EXPECT.get((page, tab, user if user in ("mgr_b", "mgr04") else "*"), {}).get(
                    "defence" if defence else "research")
                expected_ok = expect is None or expect in text
                err = exc > 0 or "Traceback" in text or not loaded or not rendered or not expected_ok
                results.append({"page": page, "tab": tab, "user": user, "ok": not err, "loaded": loaded,
                                "expected_text": expect, "expected_found": expected_ok,
                                "rendered": rendered, "why": why,
                                "exception": pg.locator('[data-testid="stException"]').first.inner_text()[:400] if exc else ""})
                if a.shots:
                    Path(a.shots).mkdir(parents=True, exist_ok=True)
                    pg.screenshot(path=str(Path(a.shots) / f"{page}_{tab or 'main'}_{user}.png"), full_page=True)
            br.close()
    finally:
        proc.terminate()
        proc.wait(timeout=20)
    bad = [r for r in results if not r["ok"]]
    print(json.dumps({"checked": len(results), "passed": len(results) - len(bad),
                      "expected_text_checked": [{"page": r["page"], "tab": r["tab"], "user": r["user"], "text": r["expected_text"],
                                                 "found": r["expected_found"]} for r in results if r["expected_text"]],
                      "errors": bad}, ensure_ascii=False, indent=1))
    shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(1 if bad or not results else 0)


if __name__ == "__main__":
    main()
