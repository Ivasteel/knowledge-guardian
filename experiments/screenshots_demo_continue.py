"""Continue the demo screenshot sequence from the pending review (after the voice record m1-m3, d1).

Writes only NEW files: d2_demo_review_approved.png, m4_search_mobile.png, m5_assistant_mobile.png,
d3_demo_manager_decision.png, and screenshots/ui_check_demo_continue.json. Live local models."""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screenshots as S  # noqa: E402


def main():
    shots = S.KG_ROOT / "screenshots"
    demo_db = S.KG_ROOT / "demo" / "state" / "kg_demo.sqlite"
    for n in ("d2_demo_review_approved", "m4_search_mobile", "m5_assistant_mobile", "d3_demo_manager_decision"):
        if (shots / f"{n}.png").exists():
            raise SystemExit(f"{n}.png exists; refusing to overwrite")
    con = sqlite3.connect(demo_db)
    rid, dept = con.execute("SELECT record_id, department FROM records WHERE state='review' ORDER BY created_at DESC").fetchone()
    rev = con.execute("SELECT user_id FROM users WHERE role='reviewer' AND department=?", (dept,)).fetchone()[0]
    mgr = con.execute("SELECT user_id FROM users WHERE role='manager' AND department=?", (dept,)).fetchone()[0]
    con.close()
    from playwright.sync_api import sync_playwright
    app = S.App({"KG_DB": str(demo_db), "KG_DEMO": "1", "KG_LIVE_MODELS": "1", "KG_RUN_DIR": str(demo_db.parent),
                 "KG_MEDIA_DIR": str(demo_db.parent / "media_uploads")}, demo_db.parent / "streamlit_demo_continue.log")
    u = lambda **q: app.base + "?" + urlencode(q)  # noqa: E731
    check = {"record": rid, "reviewer": rev, "manager": mgr}
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            d = b.new_context(color_scheme="light", locale="uk-UA", viewport=S.DESKTOP).new_page()
            d.goto(u(page="manager", tab="review", user=rev, record=rid), wait_until="networkidle", timeout=180000)
            S.settle(d)
            d.get_by_role("button", name="Ухвалити рішення").click()
            d.wait_for_selector("text=Рішення: approve", timeout=120000)
            time.sleep(1)
            check["d2_demo_review_approved"] = S.shoot(d, shots / "d2_demo_review_approved.png")
            m = b.new_context(color_scheme="light", locale="uk-UA", **S.MOBILE).new_page()
            m.goto(u(page="kb", tab="search", user="u59", q="металодетектор бракує пачки після переналагодження"),
                   wait_until="networkidle", timeout=180000)
            S.settle(m)
            m.wait_for_selector("text=Знайдено", timeout=300000)
            check["m4_search_mobile"] = S.shoot(m, shots / "m4_search_mobile.png", mobile=True)
            check["m4_results_text"] = m.locator(".kg-card .ct").all_inner_texts()[:5]
            m.goto(u(page="ask", user="u59", q="Після переналагодження лінії на новий продукт металодетектор почав "
                     "бракувати багато пачок. Що робити?", auto="1"), wait_until="networkidle", timeout=180000)
            m.wait_for_selector("text=Джерела (затверджені записи)", timeout=900000)
            S.settle(m)
            check["m5_assistant_mobile"] = S.shoot(m, shots / "m5_assistant_mobile.png", mobile=True)
            d.set_viewport_size(S.DESKTOP)
            d.goto(u(page="manager", tab="recs", user=mgr), wait_until="networkidle", timeout=180000)
            S.settle(d)
            btns = d.get_by_role("button", name="Прийняти як захід")
            if btns.count():
                btns.first.click()
                time.sleep(3)
                S.settle(d)
            check["d3_demo_manager_decision"] = S.shoot(d, shots / "d3_demo_manager_decision.png")
            b.close()
    finally:
        app.stop()
    (shots / "ui_check_demo_continue.json").write_text(json.dumps(check, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(check, ensure_ascii=False))


if __name__ == "__main__":
    main()
