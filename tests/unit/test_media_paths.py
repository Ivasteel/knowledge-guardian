"""Portable media paths (17.12.2026): records keep application-owned file paths relative to the prototype
folder; older absolute records stay readable after the folder has moved, without escaping the folder and without
reading files of another copy of the application."""
import os
from pathlib import Path

import pytest

from kg import config
from kg.workflow import KnowledgeGuardian

LEGACY_PREFIX = "/Volumes/OldSync/Workspace/07_Knowledge_Guardian/"


def make(root, rel, data=b"x"):
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)
    return f


@pytest.fixture
def root(tmp_path, monkeypatch):
    r = (tmp_path / "new" / "Application" / "07_Knowledge_Guardian").resolve()
    r.mkdir(parents=True)
    monkeypatch.setattr(config, "KG_ROOT", r)
    return r


def test_portable_path_inside_root_is_relative(root):
    f = make(root, "demo/state/media/DMV01/clean/keyframe_1.png")
    assert config.portable_path(f) == "demo/state/media/DMV01/clean/keyframe_1.png"
    assert config.portable_path(str(f)) == "demo/state/media/DMV01/clean/keyframe_1.png"


def test_portable_path_outside_root_and_empty_values_unchanged(root, tmp_path):
    other = tmp_path / "elsewhere" / "b.png"
    assert config.portable_path(other) == str(other)
    assert config.portable_path(None) is None
    assert config.portable_path("") == ""


def test_relative_value_resolves_independently_of_working_directory(root, tmp_path, monkeypatch):
    f = make(root, "demo/state/media_uploads/upload_1.wav")
    elsewhere = tmp_path / "cwd"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert config.resolve_path("demo/state/media_uploads/upload_1.wav") == f
    assert config.resolve_path(None) is None and config.resolve_path("") is None


def test_existing_absolute_path_inside_root_is_supported(root):
    f = make(root, "demo/state/media/DMV01/video_clean.mp4")
    assert config.resolve_path(str(f)) == f


def test_legacy_absolute_path_resolves_after_relocation(root):
    f = make(root, "results/dev_runs/devtest_full1/C_media/DMV01/clean/slide_preview_1.png")
    assert config.resolve_path(LEGACY_PREFIX + "results/dev_runs/devtest_full1/C_media/DMV01/clean/slide_preview_1.png") == f


def test_stale_path_never_selects_a_file_of_another_copy(root, tmp_path):
    other_copy = tmp_path / "old" / "07_Knowledge_Guardian"
    old = make(other_copy, "demo/state/media/DMV01/clean/keyframe_2.png", b"OLD")
    cur = make(root, "demo/state/media/DMV01/clean/keyframe_2.png", b"NEW")
    assert config.resolve_path(str(old)) == cur
    missing_here = make(other_copy, "demo/state/media/DMV01/clean/keyframe_9.png", b"OLD")
    r = config.resolve_path(str(missing_here))
    assert r is not None and not r.exists() and r.is_relative_to(root)


def test_path_traversal_cannot_leave_root(root, tmp_path):
    make(tmp_path, "secret.txt")
    assert config.resolve_path("../../../secret.txt") is None
    assert config.resolve_path(LEGACY_PREFIX + "../../secret.txt") is None or config.resolve_path(LEGACY_PREFIX + "../../secret.txt").is_relative_to(root)


def test_symlink_inside_root_cannot_escape(root, tmp_path):
    outside = make(tmp_path, "outside/data.png")
    (root / "demo").mkdir()
    (root / "demo" / "link").symlink_to(outside.parent, target_is_directory=True)
    assert config.resolve_path("demo/link/data.png") is None
    assert config.resolve_path(str(root / "demo" / "link" / "data.png")) is None


def test_missing_files_are_handled_gracefully(root):
    r = config.resolve_path("demo/state/media/none.png")
    assert r is not None and not r.exists()
    assert config.resolve_path("/nowhere/else/file.png") == Path("/nowhere/else/file.png")


def test_register_media_stores_relative_path_that_resolves(root, tmp_path):
    media = make(root, "demo/state/media_uploads/upload_abc.wav", b"RIFF")
    kg = KnowledgeGuardian(tmp_path / "kg.sqlite")
    mid = kg.register_media(media, "audio")
    stored = kg.conn.execute("SELECT path FROM media_files WHERE media_id=?", (mid,)).fetchone()[0]
    assert stored == "demo/state/media_uploads/upload_abc.wav"
    assert config.resolve_path(stored) == media


def test_external_media_dir_keeps_absolute_path(root, tmp_path):
    media = make(tmp_path / "external_uploads", "u.wav", b"RIFF")
    kg = KnowledgeGuardian(tmp_path / "kg.sqlite")
    mid = kg.register_media(media, "audio")
    stored = kg.conn.execute("SELECT path FROM media_files WHERE media_id=?", (mid,)).fetchone()[0]
    assert stored == str(media.resolve()) or stored == str(media)
    assert config.resolve_path(stored).resolve() == media.resolve()


def test_portable_derived_materials_and_documents(root, tmp_path):
    kf = make(root, "demo/state/media_uploads/M1_materials/keyframe_1.png")
    ext = tmp_path / "ext" / "clip_1.mp4"
    d = config.portable_derived({"transcript": "t", "materials": [{"keyframe": str(kf), "slide": None, "clip": str(ext), "start": 0}],
                                 "pptx": str(root / "demo/state/media_uploads/M1_materials/slides.pptx"),
                                 "documents": {"md": str(root / "demo/state/media_uploads/M1_materials/instruction.md")},
                                 "keyframe_times": [1.0]})
    assert d["materials"][0]["keyframe"] == "demo/state/media_uploads/M1_materials/keyframe_1.png"
    assert d["materials"][0]["slide"] is None and d["materials"][0]["clip"] == str(ext) and d["materials"][0]["start"] == 0
    assert d["pptx"] == "demo/state/media_uploads/M1_materials/slides.pptx"
    assert d["documents"]["md"] == "demo/state/media_uploads/M1_materials/instruction.md"
    assert d["transcript"] == "t" and d["keyframe_times"] == [1.0]
    assert config.portable_derived(None) == {}


def test_records_survive_a_move_of_the_prototype_folder(tmp_path, monkeypatch):
    old_root = (tmp_path / "old" / "07_Knowledge_Guardian").resolve()
    make(old_root, "demo/state/media/DMV01/video_clean.mp4", b"v")
    monkeypatch.setattr(config, "KG_ROOT", old_root)
    rel = config.portable_path(old_root / "demo/state/media/DMV01/video_clean.mp4")
    legacy_abs = str(old_root / "demo/state/media/DMV01/video_clean.mp4")
    (tmp_path / "old").rename(tmp_path / "moved_away")
    new_root = (tmp_path / "new" / "Application" / "07_Knowledge_Guardian").resolve()
    f = make(new_root, "demo/state/media/DMV01/video_clean.mp4", b"v")
    monkeypatch.setattr(config, "KG_ROOT", new_root)
    assert config.resolve_path(rel) == f
    assert config.resolve_path(legacy_abs) == f
