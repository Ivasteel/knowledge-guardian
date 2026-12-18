# -*- coding: utf-8 -*-
"""Версія 1.1: повна резервна копія демонстрації (база + медіафайли + маніфест SHA-256) і відновлення, зокрема коли
медіафайли видалено; відхилення небезпечних пакетів; захист дослідницької демонстраційної бази від скидання.
Усі руйнівні дії виконуються лише в тимчасових теках тесту."""
import importlib.util
import json
import sqlite3
import stat
import zipfile
from pathlib import Path

import pytest

from kg import maintenance as MT
from kg.config import resolve_path
from kg.management import ManagedKnowledgeGuardian
from kg.workflow import CHECKLIST

ROOT = Path(__file__).resolve().parents[2]
YES = {k: "так" for k in CHECKLIST}
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + bytes(range(64))


def make_state(tmp_path):
    state = tmp_path / "state_defence"
    state.mkdir()
    MT.write_marker(state)
    db = state / "kg_defence.sqlite"
    kg = ManagedKnowledgeGuardian(db)
    for u, n, r, d in (("own", "Власник", "manager", "Мех"), ("rev", "Фахівець", "reviewer", "Мех"),
                       ("coord", "Координатор", "coordinator", None), ("w1", "Автор", "employee", "Мех"),
                       ("w2", "Колега", "employee", "Мех")):
        kg.add_user(u, n, r, d)
    up = state / "media_uploads"
    up.mkdir()
    wav = up / "voice.wav"
    wav.write_bytes(WAV)
    kf = state / "derived" / "keyframe_01.png"
    kf.parent.mkdir()
    kf.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 40)
    mid = kg.register_media(wav, "audio", 3.0, derived={"materials": [{"keyframe": str(kf)}]})
    t = kg.assign_task("own", "w1", "Гідравліка преса", department="Мех")
    s = kg.submit("w1", t, "audio", "Прес не набирав тиск.", media_id=mid)
    rid = kg.create_ai_draft(s, {"summary": "Тиск", "facts": [], "causes": [], "actions": ["перевірити"], "outcomes": [],
                                 "recommendations": [], "missing_information": [], "unsupported_conclusions": [],
                                 "metadata": {"equipment": [], "technology": []}}, {}, {"model_id": "stub"},
                             access_level="public")
    kg.send_to_review("coord", rid)
    kg.review("rev", rid, YES)
    kg.owner_approve("own", rid, True)
    kg.conn.close()
    return state, db, wav, kf, rid


def snap(db):
    c = sqlite3.connect(db)
    out = {t: [tuple(r) for r in c.execute(f"SELECT * FROM {t} ORDER BY rowid")]
           for t in ("records", "record_versions", "reviews", "owner_approvals", "audit_log", "users", "media_files")}
    c.close()
    return out


def test_full_recovery_of_missing_media(tmp_path):
    state, db, wav, kf, rid = make_state(tmp_path)
    before, h_wav, h_kf = snap(db), MT.sha256(wav), MT.sha256(kf)
    b = MT.backup_package(db)
    assert b["ok"] and b["files"] >= 2 and b["external_media"] == 0 and b["missing_media_at_backup"] == 0
    man = MT.verify_package(b["path"])
    assert {"media_uploads/voice.wav", "derived/keyframe_01.png"} <= {f["path"] for f in man["files"]}
    # збій: медіафайли видалено, похідний файл пошкоджено, база змінена
    wav.unlink()
    kf.write_bytes(b"corrupted")
    kg = ManagedKnowledgeGuardian(db)
    kg.deactivate_user("coord", "w1")
    kg.conn.close()
    assert not wav.exists() and snap(db) != before
    r = MT.restore_package(b["path"], db)
    assert r["ok"] and "media_uploads/voice.wav" in r["files_written"] and "derived/keyframe_01.png" in r["files_overwritten"]
    assert MT.sha256(wav) == h_wav and MT.sha256(kf) == h_kf
    assert snap(db) == before
    kg = ManagedKnowledgeGuardian(db)
    row = kg.conn.execute("SELECT path, sha256 FROM media_files").fetchone()
    assert resolve_path(row["path"]).exists() and MT.sha256(resolve_path(row["path"])) == row["sha256"]
    assert kg.get_record("w2", rid)["version"]["version"] >= 1
    prev = state / r["previous_state"]
    assert (prev / db.name).exists() and (prev / "derived" / "keyframe_01.png").read_bytes() == b"corrupted"
    # попередній стан і резервні копії не потрапляють у наступну повну копію
    b2 = MT.backup_package(db)
    names = {f["path"] for f in MT.verify_package(b2["path"])["files"]}
    assert not any(n.startswith(("before_restore_", "backups/")) for n in names)


def test_db_only_backup_does_not_recover_media(tmp_path):
    state, db, wav, kf, rid = make_state(tmp_path)
    b = MT.backup(db, state / "backups")
    wav.unlink()
    MT.restore(b["path"], db)
    assert MT.integrity(db)["ok"] and not wav.exists()   # тому в інтерфейсі вона названа "лише база даних"


def tamper(pkg, out, mutate):
    with zipfile.ZipFile(pkg) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(out, "w") as z:
        for i, data in mutate(items):
            z.writestr(i, data)
    return out


def _rename(items, old, new):
    out = []
    for i, d in items:
        if i.filename == old:
            ni = zipfile.ZipInfo(new)
            out.append((ni, d))
        else:
            out.append((i, d))
    return out


def _man(items, f):
    out = []
    for i, d in items:
        if i.filename == "MANIFEST.json":
            m = json.loads(d)
            f(m)
            d = json.dumps(m).encode()
        out.append((i, d))
    return out


@pytest.mark.parametrize("name,mutate", [
    ("traversal", lambda it: _man(_rename(it, "files/media_uploads/voice.wav", "files/../../evil.wav"),
                                  lambda m: [f.update(path="../../evil.wav") for f in m["files"] if f["path"].endswith("voice.wav")])),
    ("absolute", lambda it: _rename(it, "files/media_uploads/voice.wav", "/tmp/evil.wav")),
    ("hash", lambda it: [(i, d + b"x" if i.filename.endswith("voice.wav") else d) for i, d in it]),
    ("extra", lambda it: it + [(zipfile.ZipInfo("files/extra.txt"), b"x")]),
    ("marker", lambda it: _man(it + [(zipfile.ZipInfo("files/.disposable"), b"x")],
                               lambda m: m["files"].append({"path": ".disposable", "sha256": __import__("hashlib").sha256(b"x").hexdigest(), "bytes": 1}))),
])
def test_unsafe_packages_rejected(tmp_path, name, mutate):
    state, db, wav, kf, rid = make_state(tmp_path)
    b = MT.backup_package(db)
    bad = tamper(b["path"], tmp_path / f"bad_{name}.zip", mutate)
    h = MT.sha256(db)
    with pytest.raises(ValueError):
        MT.restore_package(bad, db)
    assert MT.sha256(db) == h and not (tmp_path / "evil.wav").exists()


def test_symlink_entry_rejected(tmp_path):
    state, db, wav, kf, rid = make_state(tmp_path)
    b = MT.backup_package(db)

    def add_link(items):
        zi = zipfile.ZipInfo("files/link")
        zi.external_attr = (stat.S_IFLNK | 0o777) << 16
        return items + [(zi, b"/etc/passwd")]
    with pytest.raises(ValueError):
        MT.restore_package(tamper(b["path"], tmp_path / "bad_link.zip", add_link), db)


def test_restore_refused_outside_disposable(tmp_path):
    state, db, wav, kf, rid = make_state(tmp_path)
    b = MT.backup_package(db)
    other = tmp_path / "plain"
    other.mkdir()
    tgt = other / "kg_defence.sqlite"
    ManagedKnowledgeGuardian(tgt).conn.close()
    with pytest.raises(PermissionError):
        MT.restore_package(b["path"], tgt)                # тека без підписаної позначки
    assert not MT.is_disposable(ROOT / "demo" / "state" / "kg_demo.sqlite")   # лише перевірка, без дії
    with pytest.raises(PermissionError):
        MT.backup_package(tgt)                         # повна копія лише одноразової теки (тимчасова тека тесту)


def test_symlinked_media_dir_in_target_rejected(tmp_path):
    state, db, wav, kf, rid = make_state(tmp_path)
    b = MT.backup_package(db)
    outside = tmp_path / "outside"
    outside.mkdir()
    import shutil
    shutil.rmtree(state / "media_uploads")
    (state / "media_uploads").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        MT.restore_package(b["path"], db)
    assert list(outside.iterdir()) == []


# ---------------------------------------------------------------- захист дослідницької демонстраційної бази
def _seed_demo_module():
    spec = importlib.util.spec_from_file_location("seed_demo_mod", ROOT / "demo" / "seed_demo.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_research_demo_state_is_never_deleted(tmp_path):
    m = _seed_demo_module()
    state = tmp_path / "state"
    state.mkdir()
    (state / "kg_demo.sqlite").write_bytes(b"research")
    with pytest.raises(SystemExit):
        m.guard_existing_state(state, env={})          # без підтвердження - зупинка, нічого не змінено
    assert (state / "kg_demo.sqlite").read_bytes() == b"research"
    moved = m.guard_existing_state(state, env={m.CONFIRM_ENV: "yes"})
    assert not state.exists() and (moved / "kg_demo.sqlite").read_bytes() == b"research"   # перенесено, не видалено
    link = tmp_path / "state_link"
    link.symlink_to(moved, target_is_directory=True)
    with pytest.raises(SystemExit):
        m.guard_existing_state(link, env={m.CONFIRM_ENV: "yes"})
    assert m.guard_existing_state(tmp_path / "absent", env={}) is None
