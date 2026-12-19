# -*- coding: utf-8 -*-
"""Надійність прототипу (версія 1.1): резервні копії SQLite, перевірка цілісності, відновлення лише одноразових
демонстраційних баз, перевірка файлів, які завантажують користувачі.

Скидання і відновлення дозволені лише для одноразової теки, яка одночасно: (1) після розв’язання шляху (realpath)
є demo/state_defence цього застосунку або підтекою системної тимчасової теки; (2) не є символьним посиланням і не
містить символьних посилань на позначку чи базу; (3) не збігається із захищеними теками застосунку (results/,
datasets/, demo/state/, app/, config/, experiments/, tests/, tools/), не містить їх і не є їх предком, а також не є
предком теки застосунку (робоча тека дисертації); (4) містить звичайний файл-позначку .disposable з підписом
DISPOSABLE_SIGNATURE. Бази оцінювального прогону і дослідницька демонстраційна база ніколи не перезаписуються.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

DISPOSABLE_MARKER = ".disposable"
DISPOSABLE_SIGNATURE = "KG-DISPOSABLE-DEMO-DB v1"
APP_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DISPOSABLE = APP_ROOT / "demo" / "state_defence"
PROTECTED = ("results", "datasets", "demo/state", "app", "config", "experiments", "tests", "tools", "demo/defence_assets")

# дозволені розширення, сигнатури і граничні розміри завантажень
UPLOAD_RULES = {
    "audio": {"ext": {".wav", ".m4a", ".mp3", ".aac", ".ogg", ".webm", ".mp4"}, "max_mb": 100},
    "video": {"ext": {".mp4", ".mov", ".m4v", ".webm"}, "max_mb": 500},
}


class UploadError(ValueError):
    """Файл відхилено з повідомленням українською для користувача."""


def _sniff(data: bytes) -> str | None:
    h = data[:16]
    if h[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if h[4:8] == b"ftyp":
        return "iso"           # mp4, m4a, mov
    if h[:3] == b"ID3" or (len(h) > 1 and h[0] == 0xFF and (h[1] & 0xE0) == 0xE0):
        return "mp3"           # також ADTS AAC
    if h[:4] == b"OggS":
        return "ogg"
    if h[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if h[:4] in (b"\x00\x00\x00\x14", b"\x00\x00\x00\x18", b"\x00\x00\x00\x1c", b"\x00\x00\x00\x20"):
        return "iso"
    return None


EXT_SIGNATURE = {".wav": {"wav"}, ".m4a": {"iso"}, ".mp4": {"iso"}, ".mov": {"iso"}, ".m4v": {"iso"},
                 ".mp3": {"mp3"}, ".aac": {"mp3", "iso"}, ".ogg": {"ogg"}, ".webm": {"webm"}}


def validate_upload(data: bytes, filename: str, kind: str) -> str:
    """Повертає нормалізоване розширення або піднімає UploadError. Ім’я файлу користувача не використовується
    для збереження (файл зберігається під згенерованим ім’ям)."""
    rules = UPLOAD_RULES.get(kind)
    if rules is None:
        raise UploadError("Невідомий тип матеріалу.")
    if not data:
        raise UploadError("Файл порожній.")
    ext = Path(filename or "").suffix.lower()
    if ext not in rules["ext"]:
        raise UploadError(f"Формат {ext or 'без розширення'} не підтримується. Дозволено: {', '.join(sorted(rules['ext']))}.")
    if len(data) > rules["max_mb"] * 1024 * 1024:
        raise UploadError(f"Файл більший за {rules['max_mb']} МБ.")
    sig = _sniff(data)
    if sig not in EXT_SIGNATURE[ext]:
        raise UploadError("Вміст файлу не відповідає його розширенню; файл не збережено.")
    return ext


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def integrity(db_path) -> dict:
    """PRAGMA integrity_check і foreign_key_check у режимі лише читання."""
    conn = sqlite3.connect(f"file:{Path(db_path)}?mode=ro", uri=True)
    try:
        ic = conn.execute("PRAGMA integrity_check").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        conn.close()
    return {"integrity_check": ic, "foreign_key_violations": len(fk), "ok": ic == "ok" and not fk}


def backup(db_path, dest_dir) -> dict:
    """Узгоджена копія через SQLite backup API (безпечна під час роботи застосунку) з перевіркою цілісності."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dst = dest_dir / f"{Path(db_path).stem}_backup_{stamp}.sqlite"
    if dst.exists():
        raise FileExistsError(dst)
    src = sqlite3.connect(f"file:{Path(db_path)}?mode=ro", uri=True)
    out = sqlite3.connect(str(dst))
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()
    chk = integrity(dst)
    return {"path": str(dst), "sha256": sha256(dst), **chk}


def _within(p: Path, root: Path) -> bool:
    return p == root or root in p.parents


def check_disposable_dir(directory, require_marker=True) -> Path:
    """Повертає розв’язаний шлях одноразової теки або піднімає PermissionError з причиною (українською)."""
    raw = Path(directory).absolute()
    if raw.is_symlink():
        raise PermissionError(f"Тека є символьним посиланням: {raw}")
    d = Path(os.path.realpath(raw))
    tmp = Path(os.path.realpath(tempfile.gettempdir()))
    allowed = d == Path(os.path.realpath(DEFAULT_DISPOSABLE)) or (tmp in d.parents)
    if not allowed:
        raise PermissionError(f"Тека поза дозволеними розташуваннями одноразових баз: {d}")
    if "results" in d.parts or d.name in ("state", "app_state"):   # додатковий захист за назвою
        raise PermissionError(f"Тека оцінювального прогону чи дослідницької бази: {d}")
    app = Path(os.path.realpath(APP_ROOT))
    if _within(app, d):
        raise PermissionError(f"Тека є текою застосунку або її предком: {d}")
    for rel in PROTECTED:
        prot = Path(os.path.realpath(app / rel))
        if _within(d, prot) or _within(prot, d):
            raise PermissionError(f"Захищена тека застосунку: {prot}")
    if require_marker:
        m = raw / DISPOSABLE_MARKER
        if m.is_symlink() or not m.is_file():
            raise PermissionError(f"Немає позначки {DISPOSABLE_MARKER} (звичайного файлу) у {d}")
        if not m.read_text(encoding="utf-8", errors="replace").startswith(DISPOSABLE_SIGNATURE):
            raise PermissionError(f"Позначка {DISPOSABLE_MARKER} без підпису одноразової бази у {d}")
    return d


def write_marker(directory, note=""):
    d = check_disposable_dir(directory, require_marker=False)
    (d / DISPOSABLE_MARKER).write_text(DISPOSABLE_SIGNATURE + "\n" + note, encoding="utf-8")


def remove_disposable_dir(directory):
    """Видаляє одноразову теку цілком (після всіх перевірок)."""
    d = check_disposable_dir(directory)
    shutil.rmtree(d)


def is_disposable(target) -> bool:
    """Чи є файл бази target у дозволеній одноразовій теці (і сам не є символьним посиланням)."""
    t = Path(target).absolute()
    if t.is_symlink():
        return False
    try:
        check_disposable_dir(t.parent)
    except PermissionError:
        return False
    return True


def restore(backup_path, target) -> dict:
    """Відновлення лише в одноразову демонстраційну базу; перед заміною поточна база зберігається поруч."""
    if not is_disposable(target):
        raise PermissionError("Відновлення дозволене лише для одноразової демонстраційної бази (тека з .disposable).")
    chk = integrity(backup_path)
    if not chk["ok"]:
        raise ValueError(f"Резервна копія пошкоджена: {chk}")
    target = Path(target)
    if target.exists():
        keep = target.with_name(target.stem + "_before_restore_" +
                                datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + target.suffix)
        shutil.copy2(target, keep)
    src = sqlite3.connect(f"file:{Path(backup_path)}?mode=ro", uri=True)
    out = sqlite3.connect(str(target))
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()
    return {"restored": str(target), **integrity(target)}


# ------------------------------------------------------------------ повна резервна копія демонстрації (1.1)
PACKAGE_FORMAT = "kg-demo-backup v1"
_SKIP_TOP = ("backups", "before_restore_")


def _package_skip(rel: str, db_name: str) -> bool:
    top = rel.split("/", 1)[0]
    return (top == "backups" or top.startswith("before_restore_") or rel == DISPOSABLE_MARKER
            or rel in (db_name, db_name + "-wal", db_name + "-shm", db_name + "-journal")
            or "_before_restore_" in rel or "/__pycache__/" in f"/{rel}" or rel.endswith(".DS_Store"))


def _media_refs(db_path):
    """Шляхи файлів, на які посилається база (media_files.path і похідні матеріали)."""
    import json as _json
    from .config import resolve_path
    conn = sqlite3.connect(f"file:{Path(db_path)}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT media_id, path, derived_json FROM media_files").fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        conn.close()
    out = []
    for mid, path, der in rows:
        vals = [path]
        d = _json.loads(der or "{}")
        for m in d.get("materials") or []:
            vals += [m.get(k) for k in ("clip", "slide", "keyframe")]
        vals += [d.get("pptx"), d.get("slide_previews_pdf")] + list((d.get("documents") or {}).values())
        for v in vals:
            if v:
                out.append((mid, v, resolve_path(v)))
    return out


def backup_package(db_path, dest_dir=None) -> dict:
    """Повна копія одноразової демонстраційної бази: узгоджена копія SQLite, файли теки стану (медіафайли,
    похідні матеріали, QR-коди) з відносними шляхами, маніфест SHA-256. Файли, на які посилається база, але які лежать
    поза текою стану, у пакет не входять і перелічуються в маніфесті як зовнішні (їх не можна відновити цією копією)."""
    import json as _json
    import zipfile
    db_path = Path(db_path)
    state = check_disposable_dir(db_path.parent)
    dest_dir = Path(dest_dir) if dest_dir else state / "backups"
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out = dest_dir / f"{db_path.stem}_full_{stamp}.zip"
    if out.exists():
        raise FileExistsError(out)
    with tempfile.TemporaryDirectory(prefix="kg_pkg_") as td:
        dbcopy = Path(td) / db_path.name
        src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        dst = sqlite3.connect(str(dbcopy))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        chk = integrity(dbcopy)
        if not chk["ok"]:
            raise ValueError(f"копія бази пошкоджена: {chk}")
        files = []
        for p in sorted(state.rglob("*")):
            if not p.is_file() or p.is_symlink():
                continue
            rel = p.relative_to(state).as_posix()
            if _package_skip(rel, db_path.name):
                continue
            files.append({"path": rel, "sha256": sha256(p), "bytes": p.stat().st_size, "_src": p})
        packaged = {f["path"] for f in files}
        external, missing = [], []
        for mid, stored, rp in _media_refs(dbcopy):
            if rp is None or not rp.exists():
                missing.append({"media_id": mid, "stored_path": stored})
            else:
                try:
                    rel = Path(os.path.realpath(rp)).relative_to(state).as_posix()
                except ValueError:
                    external.append({"media_id": mid, "stored_path": stored})
                    continue
                if rel not in packaged:
                    external.append({"media_id": mid, "stored_path": stored})
        manifest = {"format": PACKAGE_FORMAT, "created": stamp, "db": {"name": db_path.name, "sha256": sha256(dbcopy),
                    "integrity_check": chk["integrity_check"]},
                    "files": [{k: v for k, v in f.items() if k != "_src"} for f in files],
                    "media_references": len(_media_refs(dbcopy)), "external_media": external,
                    "missing_media_at_backup": missing}
        with zipfile.ZipFile(out, "x", zipfile.ZIP_DEFLATED) as z:
            z.writestr("MANIFEST.json", _json.dumps(manifest, ensure_ascii=False, indent=1))
            z.write(dbcopy, "db/" + db_path.name)
            for f in files:
                z.write(f["_src"], "files/" + f["path"])
    return {"path": str(out), "sha256": sha256(out), "files": len(files), "external_media": len(external),
            "missing_media_at_backup": len(missing), "db_integrity": chk["integrity_check"], "ok": chk["ok"]}


def _safe_rel(name: str) -> str | None:
    if not name or name.startswith(("/", "\\")) or "\\" in name or ":" in name.split("/", 1)[0]:
        return None
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None
    return name


def verify_package(package) -> dict:
    """Перевіряє пакет без розпакування в цільову теку: формат, шляхи, символьні посилання, дублікати, повноту
    маніфесту, суми SHA-256 і цілісність бази. Повертає маніфест або піднімає ValueError."""
    import json as _json
    import stat
    import zipfile
    with zipfile.ZipFile(package) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(set(names)):
            raise ValueError("пакет містить дублікати шляхів")
        for i in infos:
            if stat.S_ISLNK(i.external_attr >> 16):
                raise ValueError(f"символьне посилання в пакеті: {i.filename}")
            if _safe_rel(i.filename) is None:
                raise ValueError(f"недопустимий шлях у пакеті: {i.filename}")
        if "MANIFEST.json" not in names:
            raise ValueError("немає маніфесту")
        man = _json.loads(z.read("MANIFEST.json"))
        if man.get("format") != PACKAGE_FORMAT:
            raise ValueError("невідомий формат пакета")
        dbn = "db/" + man["db"]["name"]
        expected = {"MANIFEST.json", dbn} | {"files/" + f["path"] for f in man["files"]}
        if set(names) != expected:
            raise ValueError("склад пакета не відповідає маніфесту")
        for f in man["files"]:
            rel = _safe_rel(f["path"])
            if rel is None or _package_skip(rel, man["db"]["name"]):
                raise ValueError(f"недопустимий шлях файлу: {f['path']}")
            if hashlib.sha256(z.read("files/" + f["path"])).hexdigest() != f["sha256"]:
                raise ValueError(f"сума SHA-256 не збігається: {f['path']}")
        if hashlib.sha256(z.read(dbn)).hexdigest() != man["db"]["sha256"]:
            raise ValueError("сума SHA-256 бази не збігається")
        with tempfile.TemporaryDirectory(prefix="kg_verify_") as td:
            p = Path(td) / "db.sqlite"
            p.write_bytes(z.read(dbn))
            chk = integrity(p)
        if not chk["ok"]:
            raise ValueError(f"база в пакеті пошкоджена: {chk}")
    return man


def restore_package(package, target_db) -> dict:
    """Відновлює повну копію лише в дозволену одноразову теку. Перед заміною поточна база і файли, що будуть
    перезаписані, зберігаються в before_restore_<час>/ тієї самої теки. Файли, яких немає в пакеті, не видаляються."""
    import zipfile
    target_db = Path(target_db).absolute()
    if not is_disposable(target_db):
        raise PermissionError("Відновлення дозволене лише для одноразової демонстраційної бази (тека з .disposable).")
    state = check_disposable_dir(target_db.parent)
    man = verify_package(package)
    if man["db"]["name"] != target_db.name:
        raise ValueError("пакет створено для іншої бази")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    keep = state / f"before_restore_{stamp}"
    keep.mkdir()
    if target_db.exists():
        s = sqlite3.connect(f"file:{target_db}?mode=ro", uri=True)
        d = sqlite3.connect(str(keep / target_db.name))
        try:
            s.backup(d)
        finally:
            d.close()
            s.close()
    restored, overwritten = [], []
    with zipfile.ZipFile(package) as z, tempfile.TemporaryDirectory(prefix="kg_restore_") as td:
        dbtmp = Path(td) / target_db.name
        dbtmp.write_bytes(z.read("db/" + target_db.name))
        for f in man["files"]:
            dest = state / f["path"]
            # кожен компонент шляху всередині теки стану не може бути символьним посиланням
            cur = state
            for part in Path(f["path"]).parts[:-1]:
                cur = cur / part
                if cur.is_symlink():
                    raise ValueError(f"символьне посилання в цільовому шляху: {f['path']}")
            if dest.is_symlink():
                raise ValueError(f"символьне посилання в цільовому шляху: {f['path']}")
            if Path(os.path.realpath(dest.parent)) != state and state not in Path(os.path.realpath(dest.parent)).parents:
                raise ValueError(f"шлях виходить за межі теки: {f['path']}")
            if dest.exists():
                if sha256(dest) == f["sha256"]:
                    continue
                (keep / f["path"]).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, keep / f["path"])
                overwritten.append(f["path"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".restoring")
            tmp.write_bytes(z.read("files/" + f["path"]))
            os.replace(tmp, dest)
            if sha256(dest) != f["sha256"]:
                raise ValueError(f"після запису сума не збігається: {f['path']}")
            restored.append(f["path"])
        s = sqlite3.connect(str(dbtmp))
        d = sqlite3.connect(str(target_db))
        try:
            s.backup(d)
        finally:
            d.close()
            s.close()
    chk = integrity(target_db)
    return {"restored": str(target_db), "files_written": restored, "files_overwritten": overwritten,
            "previous_state": keep.name, "external_media": man.get("external_media", []), **chk}
