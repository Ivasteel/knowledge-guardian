"""Seed the DEMONSTRATION database (separate from the frozen evaluation).

Source material: the synthetic development set datasets/dev/ and the recorded outputs of the
development run results/dev_runs/devtest_final/ (local model drafts, media materials,
recommendation proposals). Nothing from datasets/eval/ or the eval results is used or changed.

The demo leaves one situation (DEV-FOOD-01, metal detector) out of the knowledge base: in the
demonstration an employee records it by voice (the synthetic TTS file demo/media/demo_voice_DEV-FOOD-01.wav
or a new recording), the local models structure it, a reviewer approves it, and another
employee finds it and asks the assistant.

    python demo/seed_demo.py [--dev-run results/dev_runs/devtest_final]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "experiments"))

from kg import qr as kgqr  # noqa: E402
from kg.config import portable_path  # noqa: E402
from kg.workflow import CHECKLIST, KnowledgeGuardian, WorkflowError  # noqa: E402

YES = {k: "так" for k in CHECKLIST}
NOTE = "Демонстраційне рішення змодельованої ролі (синтетичні дані)"
LEFT_OUT = "DEV-FOOD-01"


CONFIRM_ENV = "KG_CONFIRM_RESEARCH_DEMO_RESET"


def guard_existing_state(state: Path, env=os.environ) -> Path | None:
    """Захист дослідницької демонстраційної бази (версія 1.1): наявну теку demo/state не видаляють. Без явного
    підтвердження (KG_CONFIRM_RESEARCH_DEMO_RESET=yes) робота зупиняється; з підтвердженням теку переносять у
    demo/state_previous_<час> (нічого не видаляється). Повертає нове місце попередньої теки або None."""
    if not state.exists() and not state.is_symlink():
        return None
    if state.is_symlink():
        raise SystemExit(f"{state} є символьним посиланням: скидання скасовано")
    if env.get(CONFIRM_ENV) != "yes":
        raise SystemExit(f"Дослідницька демонстраційна база {state.name}/ уже існує і не скидається. Щоб навмисно "
                         f"створити нову (попередню буде перенесено, не видалено), задайте {CONFIRM_ENV}=yes.")
    keep = state.with_name(f"state_previous_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}")
    state.rename(keep)
    return keep


def load_jsonl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev-run", default=str(ROOT / "results" / "dev_runs" / "devtest_final"))
    args = ap.parse_args()
    dev_run = Path(args.dev_run)
    demo = ROOT / "demo"
    state = demo / "state"
    moved = guard_existing_state(state)
    if moved:
        print("Попередню демонстраційну базу перенесено:", moved.name)
    (state / "media").mkdir(parents=True)
    cases = load_jsonl(ROOT / "datasets" / "dev" / "cases.jsonl")
    outs = {r["case_id"]: r for r in load_jsonl(dev_run / "A_structuring" / "outputs.jsonl")}
    model = json.loads((dev_run / "environment.json").read_text(encoding="utf-8")).get("llm", {})
    kg = KnowledgeGuardian(state / "kg_demo.sqlite")
    depts = sorted({c["metadata"]["department"] for c in cases})
    roles = {}
    for i, d in enumerate(depts, 1):
        kg.add_user(f"mgr{i:02d}", f"Керівник (умовний), {d}", "manager", d)
        kg.add_user(f"rev{i:02d}", f"Фахівець з перевірки (умовний), {d}", "reviewer", d)
        roles[d] = (f"mgr{i:02d}", f"rev{i:02d}")
    kg.add_user("coord", "Координатор знань (умовний)", "coordinator", None)
    for c in cases:
        m = c["metadata"]
        kg.add_user(m["author_id"], m["author_name"], "employee", m["department"])
    kg.add_user("u59", "Ірина Новак (умовна, новий працівник)", "employee", "Пакувальна дільниця")
    approved = []
    for c in cases:
        if c["case_id"] == LEFT_OUT:
            continue
        m = c["metadata"]
        mgr, rev = roles[m["department"]]
        t = kg.assign_task(mgr, m["author_id"], c["title"], "Зафіксувати практичний випадок", department=m["department"],
                           project=m.get("project"), due_date="2027-01-15", task_id=f"TASK-{c['case_id']}")
        s = kg.submit(m["author_id"], t, "text", c["narrative"], source_case_id=c["case_id"])
        o = outs[c["case_id"]]
        rid = kg.create_ai_draft(s, o["output"], o["flags"], model, access_level=m["access_level"], record_id=c["case_id"],
                                 title=c["title"], metadata={"department": m["department"], "project": m.get("project"),
                                                             "equipment": m.get("equipment", []),
                                                             "technology": m.get("technology", []), "date": m.get("date")})
        kg.send_to_review("coord", rid)
        kg.review(rev, rid, YES, comment=NOTE)
        approved.append(rid)
    # video instruction from the dev video fixture (materials copied into the demo state)
    vsrc = dev_run / "C_media" / "DMV01"
    vdst = state / "media" / "DMV01"
    shutil.copytree(vsrc / "clean", vdst / "clean")
    shutil.copy(vsrc / "fixture" / "video_clean.mp4", vdst / "video_clean.mp4")
    res = json.loads((vdst / "clean" / "pipeline_result.json").read_text(encoding="utf-8"))
    remap = lambda p: portable_path(vdst / "clean" / Path(p).name) if p else p  # noqa: E731  (stored relative to KG_ROOT)
    mats = [dict(mm, clip=remap(mm.get("clip")), slide=remap(mm.get("slide")), keyframe=remap(mm.get("keyframe")))
            for mm in res["materials"]]
    docs = {k: remap(v) for k, v in res["documents"].items()}
    met = next(c for c in cases if c["case_id"] == "DEV-MET-01")["metadata"]
    mgr, rev = roles[met["department"]]
    mid = kg.register_media(vdst / "video_clean.mp4", "video", derived={"transcript": res["transcript"]["text"],
                            "materials": mats, "pptx": remap(res["pptx"]), "documents": docs,
                            "keyframe_times": res["keyframe_times"]}, media_id="MEDIA-DEMO-DMV01")
    t = kg.assign_task(mgr, met["author_id"], "Інструкція з відео: заміна полотна стрічкової пили",
                       "Пояснити роботу на смартфон", kind="instruction", department=met["department"],
                       due_date="2027-01-20", task_id="TASK-DEMO-VIDEO")
    s = kg.submit(met["author_id"], t, "video", res["transcript"]["text"], media_id=mid, source_case_id="DEV-MET-01")
    structured = {"summary": f"Інструкція з {len(mats)} кроків, підготовлена з відео", "facts": [], "causes": [],
                  "actions": [x["instruction"] for x in mats], "outcomes": [],
                  "recommendations": [x for mm in mats for x in mm["checklist"]], "missing_information": [],
                  "unsupported_conclusions": []}
    rid = kg.create_ai_draft(s, structured, {}, model, access_level="department", record_id="INS-DEMO-DMV01",
                             title="Інструкція з відео: заміна полотна стрічкової пили",
                             metadata={"department": met["department"], "equipment": met.get("equipment", [])},
                             kind="instruction")
    kg.send_to_review("coord", rid)
    kg.review(rev, rid, YES, comment=NOTE)
    # voice file for the live demonstration (synthetic TTS of the left-out situation)
    shutil.copy(dev_run / "C_media" / "DMA01" / "fixture" / "audio_clean.wav", demo / "state" / "media" / "demo_voice_DEV-FOOD-01.wav")
    # open documentation task for the live demonstration
    food = next(c for c in cases if c["case_id"] == LEFT_OUT)["metadata"]
    kg.assign_task(roles[food["department"]][0], food["author_id"], "Зафіксувати випадок з металодетектором після переналагодження",
                   "Розповісти голосом, що сталося і що допомогло", department=food["department"],
                   project=food.get("project"), due_date="2027-01-10", task_id="TASK-DEMO-VOICE")
    # recommendation proposals recorded in the dev run (decisions are left to the manager in the demo)
    recs = json.loads((dev_run / "D_workflow" / "recommendations_raw.json").read_text(encoding="utf-8"))
    for r in recs["recommendations"]:
        try:
            kg.add_recommendation("kg_system", r["text"], r["basis"], r["rationale"], generated_by=model.get("model_id", "llm"))
        except WorkflowError:
            pass
    # continuity: the dev author marked as inactive is deactivated after approval
    for c in cases:
        if c["metadata"].get("author_active") is False and c["case_id"] != LEFT_OUT:
            kg.deactivate_user("coord", c["metadata"]["author_id"])
    for r in approved + [rid]:
        kgqr.make_qr_png(kg.qr_token(r), state / "qr" / f"{r}.png")
    (state / "README.md").write_text(
        "Демонстраційна база Knowledge Guardian (не оцінювальні результати). Джерело: datasets/dev і записані виходи "
        f"розробницького прогону {dev_run.name}. Усі дані синтетичні; рішення ролей змодельовано.\n", encoding="utf-8")
    print(f"demo database: {state / 'kg_demo.sqlite'}; approved records: {len(approved) + 1}; "
          f"recommendations: {len(kg.recommendations())}")


if __name__ == "__main__":
    main()
