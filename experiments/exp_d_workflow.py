"""Experiment D: managerial workflow integration checks on the core layer.

The application database built here (results/<run>/app_state/kg.sqlite) holds the
actual pipeline outputs of the run (LLM drafts, media materials, assistant gaps,
recommendations) and is the state shown in the screenshots.

Reviewer and manager decisions are SIMULATED research roles executed by this
script; they are not human judgements of the content."""
from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

from common import write_csv, write_json
from kg import qr as kgqr
from kg import recommendations as kgrec
from kg.roles import PermissionDenied
from kg.safety import mark_commands
from kg.config import portable_derived, resolve_path
from kg.workflow import CHECKLIST, MANDATORY_DRAFT_FIELDS, KnowledgeGuardian, WorkflowError

ALL_YES = {k: "так" for k in CHECKLIST}
SIM_NOTE = "Рішення змодельованої ролі в дослідницькому сценарії, не людська перевірка змісту"


class Checks:
    def __init__(self):
        self.items = []

    def add(self, cid, scenario, description, passed, observed=None):
        self.items.append({"check_id": cid, "scenario": scenario, "description": description,
                           "passed": bool(passed), "observed": observed})
        return passed

    def denied(self, cid, scenario, description, fn):
        try:
            fn()
        except PermissionDenied as e:
            return self.add(cid, scenario, description, True, f"PermissionDenied: {e}")
        except WorkflowError as e:
            return self.add(cid, scenario, description, True, f"WorkflowError: {e}")
        return self.add(cid, scenario, description, False, "action was NOT blocked")


def _mandatory_present(kg, record_id):
    d = kg.draft_for_review("coord", record_id)
    v, rec = d["version"], d["record"]
    c = v["content"]
    values = {"record_id": rec["record_id"], "version": v["version"], "kind": c.get("kind"),
              "classification": (c.get("classification") or {}).get("department") or (c.get("classification") or {}).get("project"),
              "situation": c.get("situation"), "facts": c.get("facts"), "actions": c.get("actions"),
              "source": (c.get("source") or {}).get("submission_id"), "ai_marking": (c.get("ai_marking") or {}).get("generated_by"),
              "state": rec["state"], "access_level": rec["access_level"]}
    missing = [f for f in MANDATORY_DRAFT_FIELDS if not values.get(f)]
    return missing


def setup_users(kg, cases):
    depts = sorted({c["metadata"]["department"] for c in cases})
    for i, d in enumerate(depts, 1):
        kg.add_user(f"mgr{i:02d}", f"Керівник (умовний), {d}", "manager", d)
        kg.add_user(f"rev{i:02d}", f"Фахівець з перевірки (умовний), {d}", "reviewer", d)
    kg.add_user("coord", "Координатор знань (умовний)", "coordinator", None)
    kg.add_user("newcomer", "Новий працівник (умовний), інший підрозділ", "employee", "Умовний інший підрозділ")
    for c in cases:
        m = c["metadata"]
        kg.add_user(m["author_id"], m["author_name"], "employee", m["department"], active=True)
    return {d: (f"mgr{i:02d}", f"rev{i:02d}") for i, d in enumerate(depts, 1)}


def run(run, data, models, params, a_res, c_res=None, e_res=None) -> dict:
    out = run.sub("D_workflow")
    app_dir = run.sub("app_state")
    db_path = app_dir / "kg.sqlite"
    if db_path.exists():
        db_path.unlink()
    kg = KnowledgeGuardian(db_path)
    ck = Checks()
    cases = data["cases"]
    roles = setup_users(kg, cases)
    llm_info = models.llm.info() if models else {"model_id": "n/a"}
    rec_ids, draft_missing = {}, {}
    same_dept_employee = {}
    for c in cases:
        same_dept_employee.setdefault(c["metadata"]["department"], set()).add(c["metadata"]["author_id"])

    # ---- 1. assignment, submission, AI draft, review, approval for every case
    for n, c in enumerate(cases):
        m = c["metadata"]
        mgr, rev = roles[m["department"]]
        task = kg.assign_task(mgr, m["author_id"], c["title"], "Зафіксувати практичний випадок для бази знань",
                              kind="incident", department=m["department"], project=m.get("project"),
                              due_date="2027-01-15", task_id=f"TASK-{c['case_id']}")
        sub = kg.submit(m["author_id"], task, "text", c["narrative"], source_case_id=c["case_id"])
        a = a_res["outputs"][c["case_id"]]
        rid = kg.create_ai_draft(sub, a["output"], a["flags"], llm_info, access_level=m["access_level"],
                                 record_id=c["case_id"], title=c["title"],
                                 metadata={"department": m["department"], "project": m.get("project"),
                                           "equipment": m.get("equipment", []), "technology": m.get("technology", []),
                                           "date": m.get("date")})
        rec_ids[c["case_id"]] = rid
        draft_missing[c["case_id"]] = _mandatory_present(kg, rid)
        # AI draft hidden from ordinary users before review
        ck.denied(f"D01-{c['case_id']}", "AI draft hidden", "Працівник не бачить проєкт, підготовлений ШІ, до перевірки",
                  lambda: kg.get_record("newcomer", rid))
        ck.add(f"D02-{c['case_id']}", "AI draft hidden", "Проєкт відсутній у пошуку працівника до перевірки",
               rid not in [r["record_id"] for r in kg.search("newcomer", c["title"], log_gap_if_empty=False)])
        ver = kg.draft_for_review("coord", rid)["version"]
        ck.add(f"D03-{c['case_id']}", "AI marking", "Проєкт позначено як підготовлений ШІ (поле і прапорець версії)",
               ver["ai_generated"] == 1 and bool(ver["content"]["ai_marking"]["generated_by"]))
        kg.send_to_review("coord", rid)
        ck.denied(f"D04-{c['case_id']}", "Publication blocked", "Публікація без завершеної перевірки блокується",
                  lambda: kg.publish("coord", rid))
        if n == 0:
            ck.denied("D05", "Roles", "Працівник не може затвердити запис", lambda: kg.review(m["author_id"], rid, ALL_YES))
            ck.denied("D06", "Roles", "Керівник не може затвердити запис замість фахівця", lambda: kg.review(mgr, rid, ALL_YES))
            ck.denied("D06b", "Roles", "Неповний контрольний перелік Д.6 не приймається",
                      lambda: kg.review(rev, rid, {"practice": "так"}))
        if n < 3:
            # simulated rework round: the reviewer asks for changes, edits, re-submits
            dec = kg.review(rev, rid, ALL_YES | {"facts_vs_assumptions": "доопрацювати"},
                            comment="Позначити неперевірену причину як припущення. " + SIM_NOTE)
            ck.add(f"D07-{c['case_id']}", "Rework", "Рішення 'доопрацювати' повертає запис до чернетки", dec == "rework"
                   and kg.record_row(rid)["state"] == "draft")
            kg.edit_draft(rev, rid, {"verified_cause": "Причину не встановлено (позначка фахівця)"},
                          note="Уточнення фахівця з перевірки")
            kg.send_to_review("coord", rid)
        dec = kg.review(rev, rid, ALL_YES, comment=SIM_NOTE)
        ck.add(f"D08-{c['case_id']}", "Approval", "Запис затверджено після повного контрольного переліку", dec == "approve"
               and kg.record_row(rid)["state"] == "approved")
        if m.get("author_active") is False:
            pass  # deactivated after all approvals (below)

    full = [cid for cid, miss in draft_missing.items() if not miss]
    ck.add("D09", "Capture: mandatory fields", f"Частка чернеток з усіма обов'язковими полями картки: {len(full)}/{len(cases)}",
           len(full) == len(cases), {k: v for k, v in draft_missing.items() if v})

    # ---- 2. authorised retrieval and negative access controls
    acc_total = acc_ok = 0
    for c in cases:
        rid = rec_ids[c["case_id"]]
        m = c["metadata"]
        lvl = m["access_level"]
        mgr, rev = roles[m["department"]]
        others = sorted(same_dept_employee[m["department"]] - {m["author_id"]})
        expect = {"newcomer": lvl == "public", "coord": True, m["author_id"]: True, mgr: True, rev: True}
        if others:
            expect[others[0]] = lvl in ("public", "department")
        for uid, exp in expect.items():
            got = kg.can_view(uid, rid)
            acc_total += 1
            acc_ok += 1 if got == exp else 0
            if got != exp:
                ck.add(f"D10-{c['case_id']}-{uid}", "Access", f"Доступ {uid} до {lvl}", False, {"expected": exp, "got": got})
    ck.add("D10", "Access", f"Права доступу відповідають рівню (public/department/restricted): {acc_ok}/{acc_total}",
           acc_ok == acc_total)
    pub = next((c for c in cases if c["metadata"]["access_level"] == "public"), None)
    restr = next((c for c in cases if c["metadata"]["access_level"] == "restricted"), None)
    if pub:
        hits = kg.search("newcomer", pub["title"])
        ck.add("D11", "Authorised retrieval", "Працівник іншого підрозділу знаходить загальнодоступний затверджений запис",
               pub["case_id"] in [h["record_id"] for h in hits], [h["record_id"] for h in hits][:3])
    if restr:
        ck.denied("D12", "Negative access", "Працівник іншого підрозділу не відкриває запис з обмеженим доступом",
                  lambda: kg.get_record("newcomer", restr["case_id"]))
        hits = kg.search("newcomer", restr["title"], log_gap_if_empty=False)
        ck.add("D13", "Negative access", "Запис з обмеженим доступом не з'являється в пошуку стороннього працівника",
               restr["case_id"] not in [h["record_id"] for h in hits])
    dep = next((c for c in cases if c["metadata"]["access_level"] == "department"), None)
    if dep:
        ck.denied("D14", "Negative access", "Запис рівня підрозділу недоступний працівнику іншого підрозділу",
                  lambda: kg.get_record("newcomer", dep["case_id"]))
    ck.denied("D15", "Roles", "Працівник не може переглядати панель керівника", lambda: kg.dashboard("newcomer"))
    ck.denied("D16", "Roles", "Працівник не може доручати завдання", lambda: kg.assign_task("newcomer", "coord", "x"))

    # ---- 3. media submissions (voice/video) -> instruction drafts with traceability
    media_records = []
    if c_res:
        for script in data["media_scripts"]:
            res = c_res["results"].get(f"{script['media_id']}-clean")
            if not res:
                continue
            case = next(x for x in cases if x["case_id"] == script["case_id"])
            m = case["metadata"]
            mgr, rev = roles[m["department"]]
            author = m["author_id"]
            task = kg.assign_task(mgr, author, f"Інструкція з {('відео' if script['kind'] == 'video' else 'голосового запису')}: {script['stages'][0]['title']}",
                                  "Пояснити роботу на смартфон; система підготує інструкцію", kind="instruction",
                                  department=m["department"], project=m.get("project"), due_date="2027-01-20",
                                  task_id=f"TASK-{script['media_id']}")
            fixture_dir = Path(res["documents"]["md"]).parents[1] / "fixture"
            src = fixture_dir / (f"video_clean.mp4" if script["kind"] == "video" else "audio_clean.wav")
            mid = kg.register_media(src, script["kind"], duration_s=None,
                                    derived=portable_derived({"transcript": res["transcript"]["text"], "materials": res["materials"],
                                             "pptx": res["pptx"], "documents": res["documents"],
                                             "keyframe_times": res["keyframe_times"]}), media_id=f"MEDIA-{script['media_id']}")
            if kg.user(author)["active"] == 0:
                continue
            sub = kg.submit(author, task, script["kind"], res["transcript"]["text"], media_id=mid,
                            source_case_id=script["case_id"])
            steps = [mm["instruction"] for mm in res["materials"]]
            structured = {"summary": f"Інструкція з {len(steps)} кроків, підготовлена з {script['kind']}-запису",
                          "facts": [], "causes": [], "actions": steps, "outcomes": [],
                          "recommendations": [x for mm in res["materials"] for x in mm["checklist"]],
                          "missing_information": [], "unsupported_conclusions": []}
            rid = kg.create_ai_draft(sub, structured, {}, llm_info, access_level=m["access_level"],
                                     record_id=f"INS-{script['media_id']}", title=task and kg.tasks()[-1]["title"],
                                     metadata={"department": m["department"], "project": m.get("project"),
                                               "equipment": m.get("equipment", []), "technology": m.get("technology", [])},
                                     kind="instruction")
            kg.send_to_review("coord", rid)
            kg.review(rev, rid, ALL_YES, comment=SIM_NOTE)
            media_records.append(rid)
            # traceability record -> submission -> media file (hash re-computed)
            v = kg.get_record(mgr, rid)["version"]
            s = kg.submission(v["source_submission_id"])
            row = kg.conn.execute("SELECT * FROM media_files WHERE media_id=?", (s["media_id"],)).fetchone()
            import hashlib
            fp = resolve_path(row["path"]) if row is not None else None
            ok = fp is not None and fp.exists() and hashlib.sha256(fp.read_bytes()).hexdigest() == row["sha256"]
            ck.add(f"D17-{script['media_id']}", "Traceability", "Запис -> вихідне подання -> медіафайл (SHA-256 збігається)", ok,
                   {"record": rid, "submission": s["submission_id"], "media": s["media_id"]})

    # ---- 4. deactivation and knowledge continuity
    inactive = [c for c in cases if c["metadata"].get("author_active") is False]
    for c in inactive:
        uid = c["metadata"]["author_id"]
        kg.deactivate_user("coord", uid)
        rid = rec_ids[c["case_id"]]
        mgr, rev = roles[c["metadata"]["department"]]
        ck.denied(f"D18-{c['case_id']}", "Deactivation", "Деактивований автор більше не може виконувати дії",
                  lambda: kg.search(uid, "будь-що"))
        got = kg.get_record(mgr, rid)
        ck.add(f"D19-{c['case_id']}", "Continuity", "Затверджене знання доступне після деактивації автора",
               got["version"]["status"] == "approved" and got["author_active"] is False)
        hits = kg.search(mgr, c["title"])
        ck.add(f"D20-{c['case_id']}", "Continuity", "Знання деактивованого автора знаходиться в пошуку",
               rid in [h["record_id"] for h in hits])
        tok = kg.qr_token(rid)
        ck.add(f"D21-{c['case_id']}", "Continuity", "QR-код запису деактивованого автора відкриває чинну версію",
               kg.resolve_qr(mgr, tok)["version"]["version"] == kg.record_row(rid)["current_version"])

    # ---- 5. versioning and history
    vcase = cases[0]
    rid = rec_ids[vcase["case_id"]]
    m = vcase["metadata"]
    mgr, rev = roles[m["department"]]
    before = kg.record_row(rid)["current_version"]
    before_content = kg.get_record(mgr, rid)["version"]["content"]
    newv = kg.start_revision(rev, rid, {"safety": "Перед зміною конфігурації погодити з відповідальним за стенд (уточнення фахівця)"},
                             note="Плановий перегляд: додано вимогу погодження")
    ck.add("D22", "Versioning", "Під час перегляду користувачі бачать попередню чинну версію",
           kg.get_record(mgr, rid)["version"]["version"] == before)
    kg.send_to_review("coord", rid)
    kg.review(rev, rid, ALL_YES, comment=SIM_NOTE)
    after = kg.record_row(rid)["current_version"]
    ck.add("D23", "Versioning", "Після затвердження перегляду чинною стає нова версія", after == newv and after > before)
    hist = kg.history(mgr, rid)
    ck.add("D24", "Versioning", "Історія містить попередню і нову затверджені версії", len(hist) >= 2 and
           any(h["version"] == before for h in hist) and any(h["version"] == after for h in hist), hist)
    old = kg._version(rid, before)["content"]
    ck.add("D25", "Versioning", "Попередню версію не змінено", old == before_content)
    try:
        kg.conn.execute("UPDATE record_versions SET content_json='{}' WHERE record_id=? AND version=?", (rid, before))
        kg.conn.commit()
        ck.add("D26", "Versioning", "Спроба змінити збережену версію в базі блокується тригером", False)
    except sqlite3.DatabaseError as e:
        kg.conn.rollback()
        ck.add("D26", "Versioning", "Спроба змінити збережену версію в базі блокується тригером", True, str(e))
    try:
        kg.conn.execute("DELETE FROM audit_log")
        kg.conn.commit()
        ck.add("D27", "Audit", "Журнал аудиту лише доповнюється (видалення блокується)", False)
    except sqlite3.DatabaseError as e:
        kg.conn.rollback()
        ck.add("D27", "Audit", "Журнал аудиту лише доповнюється (видалення блокується)", True, str(e))
    denied = kg.conn.execute("SELECT COUNT(*) n FROM audit_log WHERE allowed=0").fetchone()["n"]
    ck.add("D28", "Audit", "Заблоковані спроби записано в журнал аудиту", denied > 0, denied)

    # ---- 6. QR codes resolve to the current version (decoded independently with OpenCV)
    qr_dir = app_dir / "qr"
    qr_ok = qr_total = 0
    for c in cases:
        rid = rec_ids[c["case_id"]]
        tok = kg.qr_token(rid)
        png = qr_dir / f"{rid}.png"
        kgqr.make_qr_png(tok, png)
        decoded = kgqr.decode_qr_png(png)
        t2 = kgqr.token_from_url(decoded or "")
        got = kg.resolve_qr("coord", t2) if t2 else None
        qr_total += 1
        qr_ok += 1 if got and got["version"]["version"] == kg.record_row(rid)["current_version"] else 0
    ck.add("D29", "QR", f"QR-код (декодований OpenCV) відкриває чинну версію: {qr_ok}/{qr_total}", qr_ok == qr_total)
    tok = kg.qr_token(rec_ids[vcase["case_id"]])
    ck.add("D30", "QR", "Той самий QR-код після оновлення відкриває нову чинну версію",
           kg.resolve_qr(mgr, tok)["version"]["version"] == after)

    # ---- 7. recommendations: model proposes, only a manager decides
    rec_out = {}
    if models is not None:
        cards = [{"id": c["case_id"], "title": c["title"], "summary": a_res["outputs"][c["case_id"]]["output"]["summary"],
                  "recommendations": a_res["outputs"][c["case_id"]]["output"]["recommendations"]} for c in cases]
        rec_out = kgrec.propose(models.llm, cards, n=params["recommendations"]["n"],
                                max_tokens=params["recommendations"]["max_tokens"])
        write_json(out / "recommendations_raw.json", rec_out)
        added = []
        for r in rec_out["recommendations"]:
            try:
                added.append(kg.add_recommendation("kg_system", r["text"], r["basis"], r["rationale"],
                                                   generated_by=llm_info["model_id"]))
            except WorkflowError:
                pass
        ck.add("D31", "Recommendations", f"Рекомендації з посиланням на затверджені записи: {len(added)}/{len(rec_out['recommendations'])}",
               len(added) > 0, {"invalid_basis": [r["invalid_basis"] for r in rec_out["recommendations"]]})
        if added:
            first_mgr = roles[cases[0]["metadata"]["department"]][0]
            for uid in ("coord", roles[cases[0]["metadata"]["department"]][1], cases[0]["metadata"]["author_id"]):
                ck.denied(f"D32-{uid}", "Recommendations", f"Роль {kg.user(uid)['role']} не може ухвалити рішення щодо рекомендації",
                          lambda: kg.decide_recommendation(uid, added[0], True, "x"))
            mid = kg.decide_recommendation(first_mgr, added[0], True, "Прийнято для пілотної перевірки. " + SIM_NOTE,
                                           measure_text=None, owner_id=roles[cases[0]["metadata"]["department"]][1],
                                           due_date="2027-02-28")
            ck.add("D33", "Recommendations", "Прийнята керівником рекомендація стає заходом із вдосконалення",
                   mid is not None and len(kg.measures()) == 1)
            if len(added) > 1:
                kg.decide_recommendation(first_mgr, added[1], False, "Відхилено: недостатньо підстав. " + SIM_NOTE)
                st = {r["rec_id"]: r["status"] for r in kg.recommendations()}
                ck.add("D34", "Recommendations", "Відхилену рекомендацію збережено з обґрунтуванням, заходу не створено",
                       st[added[1]] == "rejected" and len(kg.measures()) == 1)

    # ---- 8. assistant gaps -> manager assigns documentation tasks; commands shown as text only
    if e_res:
        gaps = 0
        for tid, r in e_res["answers"].items():
            q = next(t for t in data["assistant_tasks"] if t["task_id"] == tid)
            if r["abstained"]:
                kg.log_gap("assistant_abstention", q["question"], user_id="newcomer")
                gaps += 1
            if r["commands"]:
                mk = mark_commands(r["answer"])
                ck.add(f"D35-{tid}", "Commands", "Згенеровані команди показано як текст з попередженням і не виконано",
                       mk["executed"] is False and mk["warning"] is not None, mk["commands"][:3])
        open_gaps = [g for g in kg.gaps() if g["source"] == "assistant_abstention"]
        for i, g in enumerate(open_gaps[:3]):
            dept = cases[0]["metadata"]["department"]
            kg.assign_task(roles[dept][0], cases[0]["metadata"]["author_id"] if kg.user(cases[0]["metadata"]["author_id"])["active"] else "coord",
                           f"Заповнити прогалину: {g['text'][:70]}", "Прогалина знань з журналу помічника",
                           kind="lesson", department=dept, due_date="2027-02-01", task_id=f"TASK-GAP-{i + 1}")
        ck.add("D36", "Gaps", "Відмови помічника записано як прогалини знань для керівника", len(open_gaps) == gaps, gaps)
    dash = kg.dashboard(roles[cases[0]["metadata"]["department"]][0])
    ck.add("D37", "Dashboard", "Панель керівника показує завдання, перевірки, рекомендації, заходи і прогалини",
           all(k in dash for k in ("tasks", "pending_reviews", "recommendations", "measures", "gaps")), dash)

    # ---- one record left in review (for the dashboard) and an open draft hidden from users
    last = cases[-1]
    m = last["metadata"]
    if kg.user(m["author_id"])["active"]:
        t = kg.assign_task(roles[m["department"]][0], m["author_id"], "Повторний випадок (очікує перевірки)",
                           "Зафіксувати повторення ситуації", department=m["department"], project=m.get("project"),
                           due_date="2027-01-10", task_id="TASK-PENDING-1")
        s = kg.submit(m["author_id"], t, "text", last["narrative"], source_case_id=last["case_id"])
        r = kg.create_ai_draft(s, a_res["outputs"][last["case_id"]]["output"], a_res["outputs"][last["case_id"]]["flags"],
                               llm_info, access_level=m["access_level"], record_id="PENDING-1",
                               title="Повторний випадок (очікує перевірки)")
        kg.send_to_review("coord", r)
        ck.denied("D38", "AI draft hidden", "Проєкт, що очікує перевірки, недоступний керівнику як чинне знання",
                  lambda: kg.get_record(roles[m["department"]][0], r))

    items = ck.items
    summary = {"n_checks": len(items), "passed": sum(1 for i in items if i["passed"]),
               "failed": [i for i in items if not i["passed"]],
               "by_scenario": {}}
    for i in items:
        b = summary["by_scenario"].setdefault(i["scenario"], {"n": 0, "passed": 0})
        b["n"] += 1
        b["passed"] += 1 if i["passed"] else 0
    summary["mandatory_fields_complete_share"] = len(full) / len(cases)
    summary["media_instruction_records"] = media_records
    summary["simulation_note"] = SIM_NOTE
    write_json(out / "checks.json", items)
    write_csv(out / "checks.csv", [{k: (json.dumps(v, ensure_ascii=False, default=str)[:400] if k == "observed" else v)
                                    for k, v in i.items()} for i in items])
    write_json(out / "metrics.json", summary)
    run.log(f"D: {summary['passed']}/{summary['n_checks']} checks passed")
    return {"metrics": summary, "db_path": str(db_path), "kg": kg}
