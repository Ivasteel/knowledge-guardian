"""Shared helpers for the experiment suite: run directory, data loading, models,
environment record, JSON/CSV writers."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
KG_ROOT = HERE.parent
sys.path.insert(0, str(KG_ROOT / "app"))
sys.path.insert(0, str(HERE))

from kg import config as kgconfig  # noqa: E402

FILES = ("cases.jsonl", "queries.jsonl", "assistant_tasks.jsonl", "media_scripts.jsonl", "injected_errors.jsonl")


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def load_jsonl(path: Path) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def load_split(split: str, allow_eval: bool = False) -> dict:
    """Load dev or eval data. Eval is readable only when FROZEN exists and only
    when the caller is run_all.py (allow_eval=True); the manifest hashes are verified."""
    d = KG_ROOT / "datasets" / split
    if split == "eval":
        if not allow_eval:
            raise PermissionError("eval data may only be read by experiments/run_all.py")
        if not (d / "FROZEN").exists():
            raise FileNotFoundError("datasets/eval/FROZEN does not exist: eval set not frozen")
        verify_manifest(d)
    elif not (d / "READY").exists():
        raise FileNotFoundError(f"datasets/{split}/READY does not exist")
    data = {f.split(".")[0]: load_jsonl(d / f) for f in FILES}
    data["split"] = split
    data["dir"] = str(d)
    return data


def verify_manifest(d: Path) -> dict:
    man = d / "MANIFEST_SHA256.txt"
    out = {"manifest": str(man), "checked": [], "mismatch": []}
    if not man.exists():
        out["missing_manifest"] = True
        return out
    for line in man.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        h, name = parts[0], parts[-1].lstrip("*")
        p = (d / name) if not name.startswith("/") else Path(name)
        if not p.exists():
            p = KG_ROOT / name
        if not p.exists():
            p = KG_ROOT.parent / name
        if not p.exists():
            out["mismatch"].append({"file": name, "reason": "not found"})
            continue
        actual = hashlib.sha256(p.read_bytes()).hexdigest()
        (out["checked"] if actual == h else out["mismatch"]).append({"file": name, "sha256": actual, "expected": h})
    if out["mismatch"]:
        raise RuntimeError(f"eval manifest mismatch: {out['mismatch']}")
    return out


class Run:
    def __init__(self, base: Path | None = None, run_id: str | None = None, split: str = "eval"):
        self.run_id = run_id or ("run_" + utc_stamp() + ("" if split == "eval" else f"_{split}"))
        self.dir = (base or (KG_ROOT / "results")) / self.run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.split = split
        self.t0 = time.perf_counter()
        self.log_path = self.dir / "run.log"

    def sub(self, name) -> Path:
        p = self.dir / name
        p.mkdir(parents=True, exist_ok=True)
        return p

    def log(self, msg):
        line = f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def elapsed(self):
        return time.perf_counter() - self.t0


def write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)


def append_jsonl(path, obj):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")


def write_csv(path, rows: list[dict]):
    if not rows:
        Path(path).write_text("", encoding="utf-8")
        return
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
                        for k, v in r.items()})


# ------------------------------------------------------------------ models
class Models:
    """Lazy loading of the local models (offline)."""

    def __init__(self, run: Run | None = None, seed: int = 0):
        self.s = kgconfig.settings()
        self.run = run
        self.seed = seed
        self._llm = self._emb = self._asr = None

    @property
    def llm(self):
        if self._llm is None:
            from kg.llm import LocalLLM
            c = self.s["llm"]
            self._llm = LocalLLM(kgconfig.hf_snapshot_path(c["repo_id"], c["revision"]), c["repo_id"], c["revision"],
                                 seed=self.seed, log_path=(self.run.dir / "llm_calls.jsonl") if self.run else None)
        return self._llm

    @property
    def embedder(self):
        if self._emb is None:
            from kg.embeddings import Embedder
            c = self.s["embeddings"]
            self._emb = Embedder(kgconfig.hf_snapshot_path(c["repo_id"], c["revision"]), c["repo_id"], c["revision"])
        return self._emb

    @property
    def asr(self):
        if self._asr is None:
            from kg.media import Transcriber
            self._asr = Transcriber("medium")
        return self._asr


def _version(mod):
    try:
        from importlib.metadata import version
        return version(mod)
    except Exception:
        return None


def environment_info(models: Models | None = None) -> dict:
    def sh(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
        except Exception as e:  # noqa: BLE001
            return f"unavailable: {e}"
    info = {
        "utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version, "executable": sys.executable, "prefix": sys.prefix,
        "platform": platform.platform(), "machine": platform.machine(),
        "cpu": sh(["sysctl", "-n", "machdep.cpu.brand_string"]),
        "memory_bytes": sh(["sysctl", "-n", "hw.memsize"]),
        "macos": sh(["sw_vers", "-productVersion"]),
        "ffmpeg": sh(["/opt/homebrew/bin/ffmpeg", "-version"]).splitlines()[0] if Path("/opt/homebrew/bin/ffmpeg").exists() else None,
        "tts_voice": sh(["bash", "-c", "say -v '?' | grep -i '^Lesya'"]),
        "packages": {m: _version(m) for m in ("mlx", "mlx-lm", "mlx-metal", "torch", "openai-whisper", "numpy",
                                               "sentence-transformers", "transformers", "tokenizers",
                                               "huggingface-hub", "safetensors", "streamlit", "playwright", "pillow",
                                               "python-pptx", "python-docx", "qrcode", "opencv-python-headless",
                                               "pytest", "pandas")},
        "settings": kgconfig.settings(),
        "frozen_params_sha256": kgconfig.sha256_file(kgconfig.FROZEN_FILE) if kgconfig.FROZEN_FILE.exists() else None,
        "code_sha256": {str(p.relative_to(KG_ROOT)): kgconfig.sha256_file(p)
                        for p in sorted(list((KG_ROOT / "app").rglob("*.py")) + list((KG_ROOT / "experiments").glob("*.py")))},
        "network_policy": "offline inference; HF_HUB_OFFLINE=%s" % os.environ.get("HF_HUB_OFFLINE"),
    }
    try:
        import torch
        info["torch_mps_available"] = bool(torch.backends.mps.is_available())
    except Exception:  # noqa: BLE001
        pass
    if models is not None:
        if models._llm is not None:
            info["llm"] = models._llm.info() | {"load_seconds": models._llm.load_seconds, "calls": models._llm.calls}
        if models._emb is not None:
            info["embeddings"] = models._emb.info() | {"load_seconds": models._emb.load_seconds}
        if models._asr is not None:
            info["asr"] = models._asr.info() | {"load_seconds": models._asr.load_seconds}
    # pinned model files: LFS blob names in the HF cache are SHA-256 digests of the content
    files = {}
    for key in ("llm", "embeddings"):
        c = kgconfig.settings()[key]
        try:
            snap = kgconfig.hf_snapshot_path(c["repo_id"], c["revision"])
            for p in sorted(snap.iterdir()):
                if p.suffix == ".safetensors":
                    files[f"{c['repo_id']}/{p.name}"] = Path(os.path.realpath(p)).name
        except FileNotFoundError:
            pass
    info["model_files_blob_sha256"] = files
    return info


def whisper_checkpoint_sha256():
    p = kgconfig.WHISPER_DIR / "medium.pt"
    return kgconfig.sha256_file(p) if p.exists() else None
