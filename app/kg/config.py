"""Paths, model identifiers and frozen parameters."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

KG_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = KG_ROOT / "app"
CONFIG_DIR = KG_ROOT / "config"
DATASETS_DIR = KG_ROOT / "datasets"
RESULTS_DIR = KG_ROOT / "results"

# Runtime locations outside the repository (shell counterpart: runtime_env.sh, see RUNTIME_ENVIRONMENT.md).
# One root, KG_RUNTIME; every location can be overridden by its own variable. KG_SCRATCH is the
# deprecated root of the first, temporary layout and is honoured only when KG_RUNTIME is not set.
RUNTIME = Path(os.environ.get("KG_RUNTIME") or Path.home() / "Library" / "Application Support" / "KnowledgeGuardian")
_LEGACY_SCRATCH = None if os.environ.get("KG_RUNTIME") else os.environ.get("KG_SCRATCH")
HF_HOME = Path(os.environ.get("HF_HOME") or (Path(_LEGACY_SCRATCH) / "hf_home" if _LEGACY_SCRATCH else RUNTIME / "hf_home"))
# whisper checkpoints stay in openai-whisper's own default directory unless KG_WHISPER_DIR is set
WHISPER_DIR = Path(os.environ.get("KG_WHISPER_DIR")
                   or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "whisper")
CLOUD_WORKDIR = Path(os.environ.get("KG_CLOUD_WORKDIR") or RUNTIME / "cloud_workdir")

SETTINGS_FILE = CONFIG_DIR / "kg_settings.json"
FROZEN_FILE = CONFIG_DIR / "frozen_params.json"
FREEZE_RECORD = CONFIG_DIR / "FROZEN_CONFIG_SHA256.txt"


def load_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def settings() -> dict:
    return load_json(SETTINGS_FILE)


def frozen_params() -> dict:
    return load_json(FROZEN_FILE)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def hf_snapshot_path(repo_id: str, revision: str) -> Path:
    """Local snapshot directory of a downloaded Hugging Face repository (offline)."""
    base = HF_HOME / "hub" / ("models--" + repo_id.replace("/", "--")) / "snapshots" / revision
    if not base.exists():
        raise FileNotFoundError(
            f"Model snapshot not found: {base}. Run setup_env.sh (downloads models once).")
    return base


# ------------------------------------------------------------------ portable file paths (17.12.2026)
# Stored records (media_files.path, derived_json) keep paths of application-owned files relative to KG_ROOT, so the
# database stays valid when the prototype folder moves. Older records with absolute paths remain readable.
def _inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def portable_path(p):
    """Value to store for a file path: POSIX path relative to KG_ROOT when the (resolved) file lies inside the
    prototype folder, otherwise the path unchanged (None and "" pass through)."""
    if p is None or p == "":
        return p
    try:
        return Path(p).resolve().relative_to(Path(KG_ROOT).resolve()).as_posix()
    except ValueError:
        return str(p)


def portable_derived(derived):
    """Copy of a media "derived" record (materials, pptx, slide previews, documents) with portable file paths."""
    d = dict(derived or {})
    if d.get("materials") is not None:
        d["materials"] = [dict(m, **{k: portable_path(m.get(k)) for k in ("clip", "slide", "keyframe") if k in m})
                          for m in d["materials"]]
    for k in ("pptx", "slide_previews_pdf"):
        if k in d:
            d[k] = portable_path(d[k])
    if isinstance(d.get("documents"), dict):
        d["documents"] = {k: portable_path(v) for k, v in d["documents"].items()}
    return d


def resolve_path(p):
    """Path to open for a stored value, independent of the working directory.
    - relative value: taken from KG_ROOT; None if it would leave KG_ROOT ("..", symlinks);
    - absolute value inside the current KG_ROOT: used as it is (None if a symlink leads outside);
    - absolute value of an application-owned file recorded at another location of the prototype folder (contains the
      folder name): mapped into the current KG_ROOT; a missing file is returned as a non-existent path inside KG_ROOT,
      never as a file of another copy of the application;
    - any other absolute value (explicitly configured external directory): returned unchanged.
    Returns None for None or ""; callers check .exists()."""
    if p is None or p == "":
        return None
    root = Path(KG_ROOT).resolve()
    q = Path(p)
    if not q.is_absolute():
        cand = (root / q).resolve()
        return cand if _inside(cand, root) else None
    rq = q.resolve()
    if _inside(q, root) or _inside(rq, root):
        return rq if _inside(rq, root) else None
    name = Path(KG_ROOT).name
    if name in q.parts:
        cands = []
        for i, part in enumerate(q.parts):
            if part == name and i + 1 < len(q.parts):
                c = root.joinpath(*q.parts[i + 1:]).resolve()
                if _inside(c, root):
                    cands.append(c)
        for c in cands:
            if c.exists():
                return c
        return cands[0] if cands else None
    return q
