# -*- coding: utf-8 -*-
"""Версія 1.1: резервні копії, відновлення лише одноразових баз, перевірка завантажень."""
import sqlite3

import pytest

from kg import maintenance as MT
from kg.workflow import KnowledgeGuardian

WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32


def test_validate_upload_accepts_real_signatures():
    assert MT.validate_upload(WAV, "voice.wav", "audio") == ".wav"
    assert MT.validate_upload(MP4, "IMG_0001.MOV", "video") == ".mov"
    assert MT.validate_upload(MP4, "rec.m4a", "audio") == ".m4a"


@pytest.mark.parametrize("data,name,kind", [
    (b"", "a.wav", "audio"),                       # порожній
    (WAV, "a.exe", "audio"),                       # недозволене розширення
    (b"#!/bin/sh\necho x\n" * 4, "a.wav", "audio"),  # вміст не відповідає розширенню
    (WAV, "a.wav", "video"),                       # аудіо замість відео
    (WAV, "noext", "audio"),
])
def test_validate_upload_rejects(data, name, kind):
    with pytest.raises(MT.UploadError):
        MT.validate_upload(data, name, kind)


def test_validate_upload_size_limit(monkeypatch):
    monkeypatch.setitem(MT.UPLOAD_RULES["audio"], "max_mb", 0.00001)
    with pytest.raises(MT.UploadError):
        MT.validate_upload(WAV, "a.wav", "audio")


def test_backup_integrity_and_restore_guard(tmp_path):
    db = tmp_path / "state" / "kg.sqlite"
    db.parent.mkdir()
    k = KnowledgeGuardian(db)
    k.add_user("u", "Користувач", "employee", "D")
    b = MT.backup(db, tmp_path / "backups")
    assert b["ok"] and b["integrity_check"] == "ok" and len(b["sha256"]) == 64
    # дослідницька тека state і будь-яка тека без позначки - відновлення заборонене
    with pytest.raises(PermissionError):
        MT.restore(b["path"], db)
    other = tmp_path / "results" / "run_x" / "kg.sqlite"
    other.parent.mkdir(parents=True)
    (other.parent / MT.DISPOSABLE_MARKER).write_text("x")
    with pytest.raises(PermissionError):
        MT.restore(b["path"], other)                   # results/ ніколи не відновлюється
    demo = tmp_path / "state_defence" / "kg_defence.sqlite"
    demo.parent.mkdir()
    (demo.parent / MT.DISPOSABLE_MARKER).write_text("x")
    with pytest.raises(PermissionError):
        MT.restore(b["path"], demo)                    # позначка без підпису не дає права на відновлення
    MT.write_marker(demo.parent)
    k2 = KnowledgeGuardian(demo)
    k2.add_user("other", "Інший", "employee", "D")
    k2.conn.close()
    r = MT.restore(b["path"], demo)
    assert r["ok"]
    users = {x[0] for x in sqlite3.connect(demo).execute("SELECT user_id FROM users")}
    assert "u" in users and "other" not in users
    assert list(demo.parent.glob("kg_defence_before_restore_*.sqlite"))   # попередній стан збережено


def test_integrity_detects_corruption(tmp_path):
    p = tmp_path / "bad.sqlite"
    p.write_bytes(b"SQLite format 3\x00" + b"\xff" * 4096)
    with pytest.raises(sqlite3.DatabaseError):
        MT.integrity(p)
