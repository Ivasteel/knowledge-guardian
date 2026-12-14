"""Offline check of the Knowledge Guardian runtime: venv packages, pinned model files, whisper
checkpoint and Playwright browsers. No network access, no model inference, writes nothing.

    source ./runtime_env.sh && "$KG_VENV/bin/python" -I check_runtime.py [--fast]

--fast skips content hashing of the model files. Exit code 0 only if every check passes.
Hugging Face cache rule used here: a blob named by 64 hex digits is an LFS file whose name is the
SHA-256 of its content; a blob named by 40 hex digits is a git blob whose name is
sha1("blob <size>\\0" + content). Both are cross-checked with the cached trees/<revision>.json."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from importlib import metadata
from pathlib import Path

KG_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(KG_ROOT / "app"))
from kg import config  # noqa: E402

FAST = "--fast" in sys.argv[1:]
failures: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(("ok    " if ok else "FAIL  ") + msg)
    if not ok:
        failures.append(msg)


def digest(path: Path, kind: str) -> str:
    h = hashlib.sha256() if kind == "sha256" else hashlib.sha1(b"blob %d\0" % path.stat().st_size)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


print("== resolved locations")
locs = {"python": sys.executable, "sys.prefix": sys.prefix, "KG_RUNTIME": config.RUNTIME,
        "HF_HOME": config.HF_HOME, "PLAYWRIGHT_BROWSERS_PATH": os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "(unset)"),
        "KG_WHISPER_DIR": config.WHISPER_DIR, "KG_CLOUD_WORKDIR": config.CLOUD_WORKDIR,
        "HF_HUB_OFFLINE": os.environ.get("HF_HUB_OFFLINE", "(unset)")}
for k, v in locs.items():
    print(f"      {k:26} {v}")
for k in ("sys.prefix", "HF_HOME", "PLAYWRIGHT_BROWSERS_PATH", "KG_WHISPER_DIR"):
    if re.search(r"^/private/tmp/|/claude-\d+/", str(locs[k])):
        print(f"WARN  {k} points to a temporary session directory: {locs[k]}")
if os.environ.get("HF_HOME"):
    check(Path(os.environ["HF_HOME"]) == config.HF_HOME, "HF_HOME of the environment equals kg.config.HF_HOME")

print("== packages (requirements.lock.txt)")
cfg = Path(sys.prefix) / "pyvenv.cfg"
if cfg.exists():
    print("      " + [l for l in cfg.read_text().splitlines() if l.startswith("include-system-site-packages")][0])
lock = {}
for line in (KG_ROOT / "requirements.lock.txt").read_text(encoding="utf-8").splitlines():
    if "==" in line and not line.startswith("#"):
        n, v = line.strip().split("==")
        lock[norm(n)] = v
installed = {}
for d in metadata.distributions():
    installed.setdefault(norm(d.metadata["Name"]), d.version)
bad = sorted(f"{n}: lock {v}, installed {installed.get(n)}" for n, v in lock.items() if installed.get(n) != v)
check(not bad, f"{len(lock) - len(bad)}/{len(lock)} locked distributions installed at the locked version"
      + (f"; mismatches: {bad[:10]}" if bad else ""))

print("== Hugging Face snapshots" + (" (--fast: names only, no hashing)" if FAST else ""))
hf_real = os.path.realpath(config.HF_HOME)
for key in ("llm", "embeddings"):
    c = config.settings()[key]
    try:
        snap = config.hf_snapshot_path(c["repo_id"], c["revision"])
    except FileNotFoundError as e:
        check(False, str(e))
        continue
    check(snap.name == c["revision"], f"{c['repo_id']}: snapshot directory is the pinned revision {c['revision']}")
    tree_file = snap.parents[1] / "trees" / f"{c['revision']}.json"
    tree = json.loads(tree_file.read_text())["files"] if tree_file.exists() else {}
    n_ok, problems = 0, []
    for p in sorted(x for x in snap.rglob("*") if not x.is_dir()):
        rel = p.relative_to(snap).as_posix()
        if not p.is_symlink() or not p.exists():
            problems.append(f"{rel}: not a resolving symlink")
            continue
        real = os.path.realpath(p)
        if os.path.commonpath([real, hf_real]) != hf_real:
            problems.append(f"{rel}: resolves outside HF_HOME ({real})")
            continue
        blob = os.path.basename(os.readlink(p))
        kind = "sha256" if len(blob) == 64 else "git-sha1" if len(blob) == 40 else None
        expect = (tree.get(rel, {}).get("lfs_sha256") if kind == "sha256" else tree.get(rel, {}).get("blob_id"))
        if kind is None or (tree and expect != blob):
            problems.append(f"{rel}: blob name {blob} does not match trees json ({expect})")
            continue
        if not FAST and digest(Path(real), kind) != blob:
            problems.append(f"{rel}: content {kind} differs from blob name {blob}")
            continue
        n_ok += 1
    check(not problems and n_ok > 0, f"{c['repo_id']}: {n_ok} files verified"
          + ("" if FAST else " (content hash = blob name = trees json)") + (f"; problems: {problems}" if problems else ""))

print("== whisper medium checkpoint")
try:
    import whisper
    url = whisper._MODELS["medium"]
    expected = url.split("/")[-2]
    ckpt = config.WHISPER_DIR / os.path.basename(url)
    if not ckpt.is_file():
        check(False, f"{ckpt} missing (setup_env.sh downloads it)")
    elif FAST:
        check(True, f"{ckpt} present ({ckpt.stat().st_size} bytes; hash not checked)")
    else:
        got = digest(ckpt, "sha256")
        check(got == expected, f"{ckpt} sha256 {got} {'=' if got == expected else '!='} hash in whisper._MODELS URL")
except ImportError as e:
    check(False, f"openai-whisper not importable: {e}")

print("== Playwright browsers")
try:
    import playwright
    bj = Path(playwright.__file__).parent / "driver" / "package" / "browsers.json"
    pw = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", Path.home() / "Library" / "Caches" / "ms-playwright"))
    for b in json.loads(bj.read_text())["browsers"]:
        if b["name"] in ("chromium", "chromium-headless-shell", "ffmpeg"):
            d = pw / f"{b['name'].replace('-', '_')}-{b['revision']}"
            check((d / "INSTALLATION_COMPLETE").exists(), f"{d} installed (needed by playwright {metadata.version('playwright')})")
except Exception as e:  # noqa: BLE001
    check(False, f"Playwright check failed: {e}")

print(f"== {'all checks passed' if not failures else str(len(failures)) + ' check(s) FAILED'}")
sys.exit(1 if failures else 0)
