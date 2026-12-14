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
