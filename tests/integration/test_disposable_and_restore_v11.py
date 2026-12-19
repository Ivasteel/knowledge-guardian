# -*- coding: utf-8 -*-
"""Версія 1.1: руйнівні дії (скидання, відновлення) можливі лише для одноразових тек; повний цикл резервної
копії і відновлення одноразової бази демонстрації з порівнянням записів, рішень, версій, журналу і медіафайлів.

Безпека самих тестів: для справжніх захищених шляхів застосунку і робочої теки викликаються лише неруйнівні
перевірки (check_disposable_dir, is_disposable). Видалення і відновлення виконуються тільки в тимчасових теках."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from kg import maintenance as MT
from kg.config import resolve_path
from kg.management import ManagedKnowledgeGuardian
from kg.workflow import CHECKLIST

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parents[2]          # робоча тека дисертації
YES = {k: "так" for k in CHECKLIST}


# ---------------------------------------------------------------- захищені розташування (лише перевірка, без дій)
@pytest.mark.parametrize("target", [
    ROOT / "demo" / "state",                           # дослідницька демонстраційна база
    ROOT / "results",                                  # заморожені результати
    ROOT / "datasets",
    ROOT / "app",                                      # код застосунку
    ROOT / "config",
    ROOT,                                              # тека застосунку
    ROOT / "demo",                                     # предок дослідницької бази
    WORKSPACE,                                         # робоча тека дисертації
    Path.home() / "Documents",                         # стороння тека
    Path("/"),
])
def test_protected_locations_refused(target):
    with pytest.raises(PermissionError):
        MT.check_disposable_dir(target, require_marker=False)
    assert not MT.is_disposable(target / "kg.sqlite")


def test_research_databases_are_not_disposable():
    dbs = [ROOT / "demo" / "state" / "kg_demo.sqlite", *sorted((ROOT / "results").rglob("*.sqlite"))]
    assert dbs
    for db in dbs:
        assert not MT.is_disposable(db), db


def test_temp_dirs_named_like_research_locations_refused(tmp_path):
    src = tmp_path / "src" / "kg.sqlite"
    src.parent.mkdir()
    ManagedKnowledgeGuardian(src).conn.close()
    b = MT.backup(src, tmp_path / "b")
    for sub in ("results/run_x", "state"):
        d = tmp_path / sub
        d.mkdir(parents=True)
        (d / MT.DISPOSABLE_MARKER).write_text(MT.DISPOSABLE_SIGNATURE)
        tgt = d / "kg.sqlite"
        ManagedKnowledgeGuardian(tgt).conn.close()
        h = MT.sha256(tgt)
        with pytest.raises(PermissionError):
            MT.restore(b["path"], tgt)
        assert MT.sha256(tgt) == h


def test_symlinks_refused(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    MT.write_marker(real)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(PermissionError):
        MT.remove_disposable_dir(link)                 # тека-посилання (на тимчасову теку)
    assert real.exists()
    with pytest.raises(PermissionError):
        MT.check_disposable_dir(tmp_path / "nonexistent_link_target_check", require_marker=True)
    to_protected = tmp_path / "to_results"
    to_protected.symlink_to(ROOT / "results", target_is_directory=True)
    with pytest.raises(PermissionError):
        MT.check_disposable_dir(to_protected, require_marker=False)   # лише перевірка, без видалення
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / MT.DISPOSABLE_MARKER).symlink_to(real / MT.DISPOSABLE_MARKER)
    with pytest.raises(PermissionError):
        MT.remove_disposable_dir(fake)                 # позначка-посилання
    assert fake.exists()
    db = real / "kg.sqlite"
    ManagedKnowledgeGuardian(db).conn.close()
    dblink = fake / "kg.sqlite"
    dblink.symlink_to(db)
    assert not MT.is_disposable(dblink)


def test_marker_requires_signature(tmp_path):
    d = tmp_path / "x"
    d.mkdir()
    (d / MT.DISPOSABLE_MARKER).write_text("будь-що")
    with pytest.raises(PermissionError):
        MT.remove_disposable_dir(d)
    assert d.exists()
    MT.write_marker(d)
    MT.remove_disposable_dir(d)
    assert not d.exists()


def test_seed_script_refuses_symlinked_state(tmp_path):
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "keep.txt").write_text("не видаляти")
    MT.write_marker(victim)
    link = tmp_path / "state_link"
    link.symlink_to(victim, target_is_directory=True)
    r = subprocess.run([sys.executable, "-I", str(ROOT / "demo" / "seed_defence.py")], capture_output=True, text=True,
                       env=dict(os.environ, KG_DEFENCE_STATE=str(link)))
    assert r.returncode != 0 and (victim / "keep.txt").exists()


# ---------------------------------------------------------------- повний цикл резервної копії
def snapshot(db):
    c = sqlite3.connect(db)
    q = lambda sql: [tuple(r) for r in c.execute(sql)]
    out = {"records": q("SELECT * FROM records ORDER BY record_id"),
           "versions": q("SELECT * FROM record_versions ORDER BY record_id, version"),
           "reviews": q("SELECT * FROM reviews ORDER BY review_id"),
           "owner_approvals": q("SELECT * FROM owner_approvals ORDER BY approval_id"),
           "audit": q("SELECT * FROM audit_log ORDER BY event_id"),
           "users": q("SELECT * FROM users ORDER BY user_id"),
           "media": q("SELECT media_id, path, sha256 FROM media_files ORDER BY media_id")}
    c.close()
    return out


def test_backup_restore_round_trip(tmp_path):
    state = tmp_path / "state_defence"
    r = subprocess.run([sys.executable, "-I", str(ROOT / "demo" / "seed_defence.py")], capture_output=True, text=True,
                       env=dict(os.environ, KG_DEFENCE_STATE=str(state)))
    assert r.returncode == 0, r.stderr
    db = state / "kg_defence.sqlite"
    kg = ManagedKnowledgeGuardian(db)
    wav = state / "media" / "press_voice_synthetic.wav"
    mid = kg.register_media(wav, "audio", 44.0)
    task = next(t for t in kg.tasks() if t["assignee"] == "w_press")
    sub = kg.submit("w_press", task["task_id"], "audio", "Прес втрачав тиск, олива спінилась.", media_id=mid)
    rid = kg.create_ai_draft(sub, {"summary": "Падіння тиску преса", "facts": [], "causes": [], "actions": ["перевірити хомут"],
                                   "outcomes": [], "recommendations": [], "missing_information": [],
                                   "unsupported_conclusions": [], "metadata": {"equipment": [], "technology": []}},
                             {}, {"model_id": "stub"}, access_level="public")
    kg.send_to_review("coord_b", rid)
    kg.review("rev_b", rid, YES)
    kg.owner_approve("mgr_b", rid, True)
    kg.conn.close()
    before = snapshot(db)
    assert before["owner_approvals"] and before["media"] and before["audit"]
    b = MT.backup(db, state / "backups")
    assert b["ok"] and MT.integrity(b["path"])["ok"]
    kg = ManagedKnowledgeGuardian(db)
    kg.deactivate_user("coord_b", "w_press")
    kg.assign_task("mgr_b", "w_new", "Нове доручення після копії")
    kg.conn.close()
    assert snapshot(db) != before
    res = MT.restore(b["path"], db)
    assert res["ok"]
    after = snapshot(db)
    for k in before:
        assert after[k] == before[k], k
    for _mid, path, sha in after["media"]:
        p = resolve_path(path)
        assert p.exists() and MT.sha256(p) == sha
    kg = ManagedKnowledgeGuardian(db)
    assert kg.get_record("w_new", rid)["version"]["version"] == 1
    assert kg.user("w_press")["active"]
    assert list(state.glob("kg_defence_before_restore_*.sqlite"))
